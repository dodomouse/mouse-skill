#!/usr/bin/env python3
"""Canonical transaction manager for mouse-skill external providers and Skills.

Catalog and lock files are descriptive data.  Every download, install and
process argv is constructed by the provider-specific code in this module.
"""

from __future__ import annotations

import argparse
import base64
import ctypes
import errno
import hashlib
import importlib.util
import json
import os
import platform
import re
import signal
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import urllib.parse
import uuid
import venv
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import provider_legacy_adapters as _legacy_adapters
import provider_cache as _provider_cache


ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "external-projects" / "provider-catalog.json"
LOCK_PATH = ROOT / "external-projects" / "provider-lock.json"
COMPATIBILITY_PATH = ROOT / "external-projects" / "compatibility-matrix.json"
VERSION_REGISTRY = ROOT / "wuyong-skill-versions.md"
PROCESS_CONTAINMENT = ROOT / "wuyong-task-wizard" / "scripts" / "wuyong_process_containment.py"
CODEGRAPH_INDEX_BRIDGE = (
    ROOT
    / "wuyong-task-wizard"
    / "internal-runtime"
    / "provider-hub"
    / "adapters"
    / "codegraph_index_bridge.cjs"
)
CONTRACT_TRANSACTION_ROOT = ROOT / "external-projects"

LEGACY_PROVIDER_IDS = ("graphify", "code-review-graph", "codegraph", "archify")
PREVIOUS_PROVIDER_IDS = (*LEGACY_PROVIDER_IDS, "xerj")
PROVIDER_IDS = (*PREVIOUS_PROVIDER_IDS, "moli")
PROVIDER_GROUP = "code-intelligence"
MANAGED_DIRECTORY = ".wuyong-third-party"
RUNTIME_MANIFEST = "provider-runtime.json"
INSTALL_RECEIPT = "provider-install-receipt.json"
LEGACY_INSTALL_RECEIPT = "legacy-provider-install-receipt.json"
PREVIOUS_INSTALL = "previous-install"
SNAPSHOT_MANIFEST = "snapshot.json"
ROLLBACK_RECEIPT = "provider-rollback-receipt.json"
CANDIDATE_STATE = "candidate-state.json"
CANDIDATE_LOCK = "candidate-lock.json"
CANDIDATE_COMPATIBILITY = "candidate-compatibility.json"
TRANSACTION_MARKER = ".wuyong-provider-transaction.json"
TRANSACTION_JOURNAL_SECONDARY = ".wuyong-provider-transaction.secondary.json"
TRANSACTION_CLEANUP_INTENT_PREFIX = ".provider-transaction-cleanup-"
TRANSACTION_CLEANUP_ROOT_PREFIX = ".provider-cleanup-"
INSTALL_LOCK = ".provider-install.lock"
TRANSACTION_OWNER = "owner.json"
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_FILES = 50_000
MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
MAX_VERIFICATION_DEPTH = 16
MAX_VERIFICATION_ENTRIES = 1024
MAX_VERIFICATION_FILES = 256
MAX_VERIFICATION_DIRECTORIES = 256
MAX_VERIFICATION_RELATIVE_PATH = 192
MAX_ABANDONED_PROVIDER_VERIFICATIONS = 3
MAX_FAILURE_RECEIPT_BYTES = 64 * 1024
DEFAULT_TIMEOUT_SECONDS = 180
MAX_RETAINED_RESTORE_ABANDONED = 3
# This is an audited subprocess interoperability budget, not a claim about
# the NT kernel's extended-path maximum.  Python, uv, npm and the Provider
# CLIs all have to accept every path, so installs exceeding it stop before the
# managed root is created.
# A real managed four-Provider offline install was exercised at an estimated
# maximum of 286 characters (93-character Skill root).  Keep two characters
# of measured headroom; deeper roots fail cleanly in preflight.
WINDOWS_PROVIDER_PATH_BUDGET = 288
FORBIDDEN_DATA_KEYS = {
    "install_command",
    "shell",
    "pre_install_script",
    "post_install_script",
    "arbitrary_argv",
    "command",
    "commands",
}

PROVIDER_SOURCE_CONTRACTS = {
    "graphify": {
        "repository": "https://github.com/Graphify-Labs/graphify",
        "source_kind": "pypi-wheel",
        "ecosystem": "pypi",
        "package": "graphifyy",
        "artifact_host": "files.pythonhosted.org",
    },
    "code-review-graph": {
        "repository": "https://github.com/tirth8205/code-review-graph",
        "source_kind": "pypi-wheel",
        "ecosystem": "pypi",
        "package": "code-review-graph",
        "artifact_host": "files.pythonhosted.org",
    },
    "codegraph": {
        "repository": "https://github.com/colbymchenry/codegraph",
        "source_kind": "npm-package",
        "ecosystem": "npm",
        "package": "@colbymchenry/codegraph",
        "artifact_host": "registry.npmjs.org",
    },
    "archify": {
        "repository": "https://github.com/tt-a1i/archify",
        "source_kind": "github-commit-archive",
        "ecosystem": "github-archive",
        "package": "archify",
        "artifact_host": "codeload.github.com",
    },
    "moli": {
        "repository": "https://github.com/lexmount/moli",
        "source_kind": "github-release-archive",
        "ecosystem": "github-release",
        "package": "moli",
        "artifact_host": "github.com",
    },
    "xerj": {
        "repository": "https://github.com/xerj-org/xerj",
        "source_kind": "github-release-archive",
        "ecosystem": "github-release",
        "package": "xerj",
        "artifact_host": "github.com",
    },
}
KNOWN_PLATFORMS = {"windows", "linux", "macos"}
KNOWN_ARCHITECTURES = {"x86_64", "arm64"}


class ProviderError(RuntimeError):
    pass


class _ProviderVerificationCommandFailure(ProviderError):
    """A failed Provider command whose contained process tree is closed."""

    def __init__(self, message: str, result: "CommandResult") -> None:
        super().__init__(message)
        self.result = result
        self.process_tree_closed = True


class _ProviderVerificationAbandoned(ProviderError):
    """A verification transaction preserved because cleanup was not proven."""

    def __init__(self, report: dict[str, Any]) -> None:
        super().__init__(json.dumps(report, ensure_ascii=False))
        self.report = report


class _LegacyProviderEnsureFailure(ProviderError):
    """Carry observed attempts when private-stage cleanup also fails."""

    def __init__(self, message: str, provider_results: list[dict[str, Any]]) -> None:
        super().__init__(message)
        self.provider_results = [dict(row) for row in provider_results]


class _CacheOperationUnavailable(ProviderError):
    def __init__(self, operation: str, phase: str, reason: str) -> None:
        super().__init__(reason)
        self.operation = operation
        self.phase = phase
        self.reason = reason


def legacy_adapter_module() -> Any:
    """Return the canonical static adapter module for the compatibility facade."""

    return _legacy_adapters


def legacy_facade_exports() -> dict[str, Any]:
    """Expose the historical Python surface without duplicating its implementation."""

    exports = {
        name: getattr(_legacy_adapters, name)
        for name in dir(_legacy_adapters)
        if not name.startswith("__") and name != "main"
    }
    exports.update(
        {
            "ExternalDependencyManager": ExternalDependencyManager,
            "_ProviderInstallLease": _ProviderInstallLease,
            "_InstallTargetOwnership": _InstallTargetOwnership,
            "_claim_install_target": _claim_install_target,
            "_install_ownership_matches": _install_ownership_matches,
        }
    )
    return exports


def legacy_facade_setattr(name: str, value: Any) -> None:
    """Forward compatibility monkey-patches to their canonical owner."""

    if name in {
        "ExternalDependencyManager",
        "_ProviderInstallLease",
        "_InstallTargetOwnership",
        "_claim_install_target",
        "_install_ownership_matches",
    }:
        globals()[name] = value
    else:
        setattr(_legacy_adapters, name, value)


def legacy_cli_main(argv: list[str] | None = None) -> int:
    """Run the historical CLI contract through Provider Manager's canonical API."""

    args = _legacy_adapters.build_parser().parse_args(argv)
    if args.skip_external_dependencies:
        report = {"status": "skipped", "mode": "skip", "providers": [], "exit_code": 0}
    else:
        mode = "check" if args.check else "plan" if args.plan or args.dry_run else args.mode
        manifest = _legacy_adapters.load_manifest(args.manifest)
        adapter = ExternalDependencyManager(
            manifest,
            _legacy_adapters.build_context(args),
        )
        report = adapter.run(mode=mode, provider_ids=args.provider, offline=args.offline)
    if args.format == "json":
        print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(_legacy_adapters.format_text_report(report))
    return int(report.get("exit_code", 1))


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str
    truncated: bool
    timed_out: bool
    background_processes_started: bool


class _ProviderVerificationDirectoryGuard:
    """Keep durable verification directories bound while Provider commands run."""

    def __init__(self) -> None:
        self._expected: list[tuple[Path, tuple[int, int]]] = []
        self._windows_pins = _provider_cache._MaterializationDirectoryPins()
        self._posix_fds: list[int] = []

    def pin(self, path: Path, expected: tuple[int, int]) -> None:
        path = Path(os.path.abspath(path))
        _assert_plain_existing_ancestry(path, "Provider verification directory")
        if _is_indirect(path) or not path.is_dir() or _path_identity(path) != expected:
            raise ProviderError(f"Provider verification directory identity changed: {path}")
        if os.name == "nt":
            self._windows_pins.pin(path, expected)
        else:
            if not hasattr(os, "O_DIRECTORY") or not hasattr(os, "O_NOFOLLOW"):
                raise ProviderError("POSIX no-follow verification directory descriptors are unavailable")
            descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            metadata = os.fstat(descriptor)
            observed = (int(metadata.st_dev), int(metadata.st_ino))
            if observed != expected or not stat.S_ISDIR(metadata.st_mode):
                os.close(descriptor)
                raise ProviderError(f"Provider verification directory handle changed: {path}")
            self._posix_fds.append(descriptor)
        self._expected.append((path, expected))

    def assert_current(self) -> None:
        for path, expected in self._expected:
            if _is_indirect(path) or not path.is_dir() or _path_identity(path) != expected:
                raise ProviderError(f"Provider verification directory changed while in use: {path}")
        for descriptor, (_path, expected) in zip(self._posix_fds, self._expected):
            metadata = os.fstat(descriptor)
            if not stat.S_ISDIR(metadata.st_mode) or (int(metadata.st_dev), int(metadata.st_ino)) != expected:
                raise ProviderError("Provider verification directory descriptor identity changed")

    def close(self) -> None:
        self._windows_pins.close()
        while self._posix_fds:
            descriptor = self._posix_fds.pop()
            try:
                os.close(descriptor)
            except OSError:
                pass
        self._expected.clear()


@dataclass(frozen=True)
class ProviderSpec:
    provider_id: str
    catalog: dict[str, Any]
    lock: dict[str, Any]
    compatibility: dict[str, Any]

    @property
    def version(self) -> str:
        return str(self.lock.get("version") or "")

    @property
    def adapter_version(self) -> str:
        return str(self.lock.get("adapter_version") or self.catalog.get("adapter_version") or "1.0")

    @property
    def lock_id(self) -> str:
        identity = str(self.lock.get("git_commit") or self.lock.get("artifact_sha256_or_registry_integrity") or "")
        suffix = re.sub(r"[^A-Za-z0-9]", "", identity)[0:12] or "locked"
        version = re.sub(r"[^A-Za-z0-9._-]", "-", self.version)
        return f"{version}-{suffix}"

    @property
    def physical_directory(self) -> str:
        """Short stable physical name; full logical identity remains in receipts."""

        provider = re.sub(r"[^A-Za-z0-9._-]", "-", self.provider_id)[:32]
        row_digest = _canonical_digest(self.lock).removeprefix("sha256:")[:10]
        return f"{provider}-{row_digest}"

    @property
    def stage_directory(self) -> str:
        return {
            "graphify": "g",
            "code-review-graph": "r",
            "codegraph": "c",
            "archify": "a",
            "xerj": "x",
            "moli": "m",
        }.get(self.provider_id, self.provider_id[:8])


@dataclass
class StagedProvider:
    spec: ProviderSpec
    payload_root: Path
    executable: Path
    interpreter: Path | None
    receipt: dict[str, Any]


@dataclass(frozen=True)
class _InstallTargetOwnership:
    provider_id: str
    target: Path
    expected_parent: Path
    nonce: str
    device: int
    inode: int
    transaction_id: str = ""

    @property
    def marker(self) -> Path:
        return self.target / _legacy_adapters.INSTALL_TRANSACTION_MARKER


def _path_identity(path: Path) -> tuple[int, int]:
    observed = path.lstat()
    return int(observed.st_dev), int(observed.st_ino)


def _write_json_atomic_new(path: Path, payload: dict[str, Any]) -> dict[str, Any]:
    parent = path.parent.expanduser().absolute()
    if _legacy_adapters._is_indirect(parent) or not parent.is_dir():
        raise ValueError(f"provider receipt parent is missing or indirect: {parent}")
    target = parent / path.name
    if _legacy_adapters._lexists(target):
        raise FileExistsError(f"provider receipt already exists; overwrite_policy=never: {target}")
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    raw_digest = hashlib.sha256(raw).hexdigest()
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(parent))
    temporary = Path(temporary_name)
    temporary_identity: tuple[int, int] | None = None
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        temporary_identity = _path_identity(temporary)
        _provider_cache.claim_path_no_replace(
            temporary,
            target,
            expected_source_identity=temporary_identity,
        )
        published_identity = _path_identity(target)
        if (
            published_identity != temporary_identity
            or target.stat().st_size != len(raw)
            or _file_sha256(target) != raw_digest
        ):
            raise ValueError("provider receipt changed during atomic publication")
        return {
            "bytes": len(raw),
            "sha256": raw_digest,
            "device": int(temporary_identity[0]),
            "inode": int(temporary_identity[1]),
        }
    except BaseException as exc:
        cleanup_errors: list[str] = []
        if _legacy_adapters._lexists(temporary):
            if temporary_identity is None or not _provider_cache.delete_regular_file_if_exact(
                temporary,
                expected_bytes=len(raw),
                expected_sha256=raw_digest,
                expected_identity=temporary_identity,
            ):
                cleanup_errors.append("temporary receipt cleanup deferred: identity changed")
        if cleanup_errors:
            raise OSError(f"{exc}; " + "; ".join(cleanup_errors)) from exc
        raise


def _write_json_atomic_replace(path: Path, payload: dict[str, Any]) -> None:
    """Advance the fixed-identity, two-slot transaction journal.

    One slot always remains a complete prior generation while the other is
    rewritten through an already-opened exact object.  This avoids replacing
    an unknown same-name object and makes an interruption during the write
    recoverable without discovering or deleting temporary path names.
    """

    if path.name != TRANSACTION_MARKER:
        raise ProviderError("mutable JSON replacement is restricted to the transaction journal")
    current = _load_transaction_journal(path, "Provider transaction journal")
    identities = _journal_slot_identity_map(current)
    current_slot = str(current.pop("_journal_slot", ""))
    if current_slot not in identities:
        raise ProviderError("Provider transaction journal active slot is invalid")
    current_generation = int(current.get("journal_generation", -1))
    if current_generation < 0:
        raise ProviderError("Provider transaction journal generation is invalid")
    current_path = path.with_name(current_slot)
    current_raw = current_path.read_bytes()
    current_identity = _path_identity(current_path)
    if current_identity != identities[current_slot]:
        raise ProviderError("Provider transaction journal active object identity changed")
    next_slot = (
        TRANSACTION_JOURNAL_SECONDARY if current_slot == TRANSACTION_MARKER else TRANSACTION_MARKER
    )
    next_path = path.with_name(next_slot)
    next_payload = dict(payload)
    next_payload.pop("_journal_slot", None)
    next_payload["journal_generation"] = current_generation + 1
    next_payload["previous_journal"] = {
        "slot": current_slot,
        "generation": current_generation,
        "bytes": len(current_raw),
        "sha256": hashlib.sha256(current_raw).hexdigest(),
        "device": int(current_identity[0]),
        "inode": int(current_identity[1]),
    }
    raw = (json.dumps(next_payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    _test_pause_point("journal-before-replace")
    try:
        _provider_cache.rewrite_regular_file_exact(
            next_path,
            raw,
            expected_identity=identities[next_slot],
        )
    except (_provider_cache.CacheError, OSError) as exc:
        raise ProviderError(f"transaction journal slot publication failed: {exc}") from exc


def _publish_json_no_replace(candidate: Path, target: Path, payload: dict[str, Any], label: str) -> dict[str, Any]:
    """Write JSON privately, then atomically claim an absent public target."""

    if _lexists(candidate) or _lexists(target):
        raise ProviderError(f"{label} candidate or target already exists")
    _write_json_atomic_new(candidate, payload)
    digest, size = _file_sha256_size(candidate)
    metadata = candidate.lstat()
    identity = {
        "bytes": size,
        "sha256": digest,
        "device": int(metadata.st_dev),
        "inode": int(metadata.st_ino),
    }
    try:
        _provider_cache.claim_path_no_replace(
            candidate,
            target,
            expected_source_identity=(identity["device"], identity["inode"]),
        )
    except (OSError, _provider_cache.CacheError) as exc:
        raise ProviderError(f"{label} atomic publication failed: {exc}") from exc
    observed = target.lstat()
    if (
        not target.is_file()
        or _is_indirect(target)
        or target.stat().st_size != size
        or _file_sha256(target) != digest
        or (int(observed.st_dev), int(observed.st_ino)) != (identity["device"], identity["inode"])
    ):
        raise ProviderError(f"{label} changed during atomic publication")
    return identity


def _test_pause_point(state_name: str) -> None:
    if os.environ.get("WUYONG_PROVIDER_TEST_MODE") != "1" or os.environ.get("WUYONG_PROVIDER_TEST_PAUSE_AT") != state_name:
        return
    ready = os.environ.get("WUYONG_PROVIDER_TEST_PAUSE_FILE")
    if ready:
        Path(ready).write_text(json.dumps({"state": state_name, "pid": os.getpid()}) + "\n", encoding="utf-8")
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        time.sleep(0.1)
    raise ProviderError(f"test pause timed out: {state_name}")


def _claim_install_target(
    provider_id: str,
    *,
    target: Path,
    expected_parent: Path,
    nonce: str | None = None,
    transaction_id: str = "",
    candidate: Path | None = None,
    prepared_source: Path | None = None,
    identity_callback: Any | None = None,
) -> _InstallTargetOwnership:
    unresolved = target.expanduser().absolute()
    parent = expected_parent.expanduser().absolute()
    _assert_plain_existing_ancestry(parent, "legacy Provider claim parent")
    if unresolved.parent != parent:
        raise ValueError(f"refusing install claim outside fixed provider parent: {unresolved}")
    parent.mkdir(parents=True, exist_ok=True)
    _assert_plain_existing_ancestry(parent, "legacy Provider claim parent")
    if _legacy_adapters._is_indirect(parent) or not parent.is_dir():
        raise ValueError(f"provider parent is missing or indirect: {parent}")
    nonce = nonce or uuid.uuid4().hex
    candidate = candidate or parent / f".{unresolved.name}.wuyong-claim-{nonce[:12]}"
    if candidate.parent != parent or candidate == unresolved:
        raise ValueError(f"refusing install claim candidate outside fixed provider parent: {candidate}")
    if _legacy_adapters._lexists(candidate):
        raise FileExistsError(f"provider claim candidate already exists: {candidate}")
    candidate.mkdir(mode=0o700)
    try:
        if _legacy_adapters._is_indirect(candidate) or not candidate.is_dir():
            raise ValueError(f"claimed provider candidate became indirect: {candidate}")
        device, inode = _path_identity(candidate)
        ownership = _InstallTargetOwnership(
            provider_id,
            unresolved,
            parent,
            nonce,
            device,
            inode,
            transaction_id,
        )
        if prepared_source is not None:
            prepared_source = prepared_source.expanduser().absolute()
            _safe_copy_tree(prepared_source, candidate)
        _write_json_atomic_new(
            candidate / _legacy_adapters.INSTALL_TRANSACTION_MARKER,
            {
                "schema_version": "1.1" if transaction_id else "1.0",
                "provider_id": provider_id,
                "target": str(unresolved),
                "transaction_id": transaction_id,
                "transaction_nonce": nonce,
            },
        )
        cleanup_identity = _tree_cleanup_identity(candidate)
        if identity_callback is not None:
            identity_callback(ownership, cleanup_identity)
        _test_pause_point("legacy-claim-candidate-ready")
        try:
            _provider_cache.claim_path_no_replace(
                candidate,
                unresolved,
                expected_source_identity=(ownership.device, ownership.inode),
            )
        except FileExistsError as exc:
            raise FileExistsError(
                f"provider target appeared before atomic claim; overwrite_policy=never: {unresolved}"
            ) from exc
        if not _install_ownership_matches(ownership):
            raise ValueError("provider transaction ownership could not be revalidated")
        return ownership
    except BaseException as exc:
        # The candidate may have been replaced after the failed claim.  No
        # durable outer journal necessarily exists at this point, so its
        # self-described marker cannot authorize cleanup.  Preserve either
        # name and let a journal-backed recovery decide later.
        if _legacy_adapters._lexists(unresolved) or _legacy_adapters._lexists(candidate):
            raise ValueError(f"{exc}; ownership-unproven-preserved: {unresolved}") from exc
        raise


def _install_ownership_matches(ownership: _InstallTargetOwnership) -> bool:
    target = ownership.target
    try:
        _assert_plain_existing_ancestry(ownership.expected_parent, "legacy Provider ownership parent")
        if target.parent != ownership.expected_parent:
            return False
        if not _legacy_adapters._lexists(target) or _legacy_adapters._is_indirect(target) or not target.is_dir():
            return False
        if _path_identity(target) != (ownership.device, ownership.inode):
            return False
        marker = json.loads(ownership.marker.read_text(encoding="utf-8"))
        schema_version = marker.get("schema_version")
        return (
            isinstance(marker, dict)
            and schema_version in {"1.0", "1.1"}
            and marker.get("provider_id") == ownership.provider_id
            and marker.get("target") == str(target)
            and marker.get("transaction_nonce") == ownership.nonce
            and (
                (schema_version == "1.1" and bool(ownership.transaction_id) and marker.get("transaction_id") == ownership.transaction_id)
                or (schema_version == "1.0" and not ownership.transaction_id)
            )
            and _path_identity(target) == (ownership.device, ownership.inode)
        )
    except (OSError, UnicodeError, ValueError):
        return False


class _ProviderInstallLease:
    """Canonical cross-process lease used by the legacy compatibility coordinator."""

    def __init__(self, codex_home: Path, provider_id: str, timeout_seconds: float):
        self.codex_home = codex_home.expanduser().absolute().resolve(strict=False)
        self.provider_id = provider_id
        self.timeout_seconds = max(0.05, float(timeout_seconds))
        self.descriptor: int | None = None

    @property
    def path(self) -> Path:
        return self.codex_home / _legacy_adapters.INSTALL_LOCK_DIRECTORY / f"{self.provider_id}.lock"

    def acquire(self) -> "_ProviderInstallLease":
        lock_directory = self.path.parent
        lock_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        if _legacy_adapters._is_indirect(lock_directory) or not lock_directory.is_dir():
            raise ValueError(f"provider install lock directory is indirect: {lock_directory}")
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
        descriptor = os.open(self.path, flags, 0o600)
        try:
            if _legacy_adapters._is_indirect(self.path) or not stat.S_ISREG(os.fstat(descriptor).st_mode):
                raise ValueError(f"provider install lock is indirect or non-regular: {self.path}")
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
                        raise TimeoutError(f"timed out waiting for provider install lease: {self.provider_id}") from exc
                    time.sleep(0.05)
            self.descriptor = descriptor
            return self
        except BaseException:
            os.close(descriptor)
            raise

    def release(self) -> None:
        descriptor, self.descriptor = self.descriptor, None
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


class _LegacyCoordinatorMethods:
    """Canonical coordinator behind both the historical CLI and root install."""

    def _initialize_legacy(
        self,
        manifest: dict[str, Any],
        context: Any,
        *,
        installation_id: str | None = None,
        defer_finalize: bool = False,
    ) -> None:
        self.adapter = _legacy_adapters.LegacyProviderAdapter(manifest, context)
        self.manifest = manifest
        self.context = context
        self.providers = self.adapter.providers
        self.installation_id = installation_id or uuid.uuid4().hex
        self.defer_finalize = defer_finalize
        self._pending_install_rollbacks: dict[str, _InstallTargetOwnership] = {}
        self._pending_legacy_claim_intents: dict[str, dict[str, Any]] = {}
        self._last_install_rollback_status = ""
        self._last_install_rollback_error = ""
        self._rollback_result: dict[str, Any] | None = None
        self._committed = False
        self._legacy_selected_provider_ids = list(_legacy_adapters.DEFAULT_PROVIDER_IDS)
        self._legacy_selection_is_default = True

    def detect(self, provider_id: str, *, offline: bool = False) -> dict[str, Any]:
        return self.adapter.detect(provider_id, offline=offline)

    def _base_result(self, provider_id: str) -> dict[str, Any]:
        return self.adapter._base_result(provider_id)

    def plan_install(self, provider_id: str, *, staging_root: Path | None = None) -> dict[str, Any]:
        return self.adapter.plan_install(provider_id, staging_root=staging_root)

    def _claim_pending_path_install(
        self,
        provider_id: str,
        *,
        target: Path,
        expected_parent: Path,
        prepared_source: Path | None = None,
    ) -> _InstallTargetOwnership:
        fixed_targets = {
            "cli-anything": (self.context.codex_home / "skills" / "cli-anything", self.context.codex_home / "skills"),
        }
        expected = fixed_targets.get(provider_id)
        if expected is None or target.expanduser().absolute() != expected[0].expanduser().absolute() or expected_parent.expanduser().absolute() != expected[1].expanduser().absolute():
            raise ValueError(f"refusing non-canonical install target for {provider_id}")
        _assert_plain_existing_ancestry(expected_parent.expanduser().absolute(), f"legacy {provider_id} parent")
        nonce = uuid.uuid4().hex
        candidate = expected_parent.expanduser().absolute() / (
            f".{target.name}.wuyong-claim-{self.transaction_id[:12]}-{nonce[:12]}"
        )
        self._pending_legacy_claim_intents[provider_id] = {
            "provider_id": provider_id,
            "state": "prepared",
            "target": str(target.expanduser().absolute()),
            "candidate": str(candidate),
            "expected_parent": str(expected_parent.expanduser().absolute()),
            "nonce": nonce,
            "transaction_id": self.transaction_id,
        }
        def persist_candidate_identity(
            ownership: _InstallTargetOwnership,
            cleanup_identity: dict[str, Any],
        ) -> None:
            self._pending_legacy_claim_intents[provider_id].update(
                {
                    "state": "candidate-ready",
                    "device": ownership.device,
                    "inode": ownership.inode,
                    "cleanup_identity": cleanup_identity,
                }
            )
            if getattr(self, "_begun", False):
                self._journal_state("legacy-candidate-prepared")
        ownership = _claim_install_target(
            provider_id,
            target=target,
            expected_parent=expected_parent,
            nonce=nonce,
            transaction_id=self.transaction_id,
            candidate=candidate,
            prepared_source=prepared_source,
            identity_callback=persist_candidate_identity,
        )
        self._pending_install_rollbacks[provider_id] = ownership
        self._pending_legacy_claim_intents[provider_id]["state"] = "claimed"
        if getattr(self, "_begun", False):
            self._journal_state(self._journal_state_name)
        return ownership

    def _rollback_pending_install(self, provider_id: str) -> tuple[str, str]:
        ownership = self._pending_install_rollbacks.get(provider_id)
        if ownership is None:
            return "not-recorded", "no exact newly-created footprint was recorded for rollback"
        if not _install_ownership_matches(ownership):
            return "ownership-unproven-preserved", "provider target ownership changed or could not be proven; target was preserved"
        intent = self._pending_legacy_claim_intents.get(provider_id)
        if intent is not None:
            intent["state"] = "cleanup-started"
            if getattr(self, "_begun", False):
                self._journal_state(self._journal_state_name)
        try:
            cleanup_identity = intent.get("cleanup_identity") if isinstance(intent, dict) else None
            if not isinstance(cleanup_identity, dict):
                raise ValueError("legacy Provider rollback has no durable cleanup identity")
            _remove_tree_exact_manifest(
                ownership.target,
                cleanup_identity,
                f"legacy Provider rollback {provider_id}",
            )
        except (OSError, ValueError) as exc:
            return "failed", f"new provider footprint rollback failed: {exc}"
        self._pending_install_rollbacks.pop(provider_id, None)
        self._pending_legacy_claim_intents.pop(provider_id, None)
        if getattr(self, "_begun", False):
            self._journal_state(self._journal_state_name)
        return "completed", ""

    def _finalize_pending_install(self, provider_id: str) -> tuple[bool, str]:
        ownership = self._pending_install_rollbacks.get(provider_id)
        if ownership is None:
            return True, ""
        if not _install_ownership_matches(ownership):
            return False, "provider transaction ownership changed before finalization"
        try:
            intent = self._pending_legacy_claim_intents.get(provider_id)
            cleanup_identity = intent.get("cleanup_identity") if isinstance(intent, dict) else None
            if not isinstance(cleanup_identity, dict):
                return False, "provider transaction marker has no durable cleanup identity"
            _delete_tree_manifest_file(
                ownership.target,
                cleanup_identity,
                _legacy_adapters.INSTALL_TRANSACTION_MARKER,
                f"legacy Provider marker {provider_id}",
            )
        except OSError as exc:
            return False, f"provider transaction marker finalization failed: {exc}"
        self._pending_install_rollbacks.pop(provider_id, None)
        self._pending_legacy_claim_intents.pop(provider_id, None)
        return True, ""

    def _execute_plan(self, provider_id: str, plan: dict[str, Any]) -> tuple[bool, str]:
        self._last_install_rollback_status = ""
        self._last_install_rollback_error = ""
        ok, error = self.adapter.install_candidate(
            provider_id,
            plan,
            claim_target=self._claim_pending_path_install,
        )
        if not ok:
            status, rollback_error = self._rollback_pending_install(provider_id)
            self._last_install_rollback_status = status
            self._last_install_rollback_error = rollback_error
            if status not in {"not-recorded", "completed"}:
                error = f"{error}; rollback_status={status}"
            if rollback_error and status != "not-recorded":
                error = f"{error}; {rollback_error}"
        return ok, error

    def ensure(self, provider_ids: list[str] | None = None, *, offline: bool = False, install_optional: bool = False) -> dict[str, Any]:
        selected = provider_ids or list(_legacy_adapters.DEFAULT_PROVIDER_IDS)
        unknown = [provider_id for provider_id in selected if provider_id not in self.providers]
        if unknown:
            raise ValueError(f"unknown provider: {unknown[0]}")
        standalone = bool(self._legacy_only and not self._begun)
        if standalone:
            # The selected legacy set is part of the immutable transaction
            # owner.  A crash receipt cannot later expand, shrink, or relabel
            # that set merely by rewriting its self-described observations.
            self._legacy_selected_provider_ids = list(selected)
            self._legacy_selection_is_default = provider_ids is None
            recovery = _restore_interrupted_installation(
                self.target_root,
                catalog={},
                lock={},
                compatibility={},
                specs=[],
                skills=[],
            )
            if recovery and recovery.get("status") == "finalized-legacy-committed":
                receipt = _load_json(
                    self.managed_root / LEGACY_INSTALL_RECEIPT,
                    "recovered legacy Provider commit receipt",
                )
                recovered_report = receipt.get("legacy_report")
                if not isinstance(recovered_report, dict) or int(recovered_report.get("exit_code", 1)) != 0:
                    raise ProviderError("recovered legacy Provider receipt has no successful report")
                recovered_ids = [
                    str(row.get("provider_id") or "")
                    for row in recovered_report.get("providers") or []
                    if isinstance(row, dict)
                ]
                if recovered_ids == selected:
                    return {
                        **recovered_report,
                        "installation_id": receipt["installation_id"],
                        "transaction_recovery": recovery,
                    }
            self.begin()
        leases: list[_ProviderInstallLease] = []
        try:
            for provider_id in sorted({item for item in selected if install_optional or bool(self.providers[item]["required"])}):
                lease = _ProviderInstallLease(self.context.codex_home, provider_id, self.context.timeout_seconds)
                lease.acquire()
                leases.append(lease)
            report = self._ensure_locked(selected, offline=offline, install_optional=install_optional)
            if standalone:
                if int(report.get("exit_code", 1)) == 0:
                    self.validate_pending()
                    self._journal_state("legacy-verified")
                    report["legacy_commit_receipt"] = self._publish_legacy_commit(report)
                    self._committed = True
                    try:
                        self._journal_state(
                            "legacy-receipt-published",
                            transaction_payload_identity=report["legacy_commit_receipt"]["transaction_payload_identity"],
                        )
                    except Exception as exc:
                        report["commit_journal_warning"] = str(exc)
                    self._test_pause("legacy-receipt-published")
                    report["transaction_commit"] = self._release_legacy_claims(validated=True)
                    self._test_pause("legacy-marker-released")
                    report["transaction_cleanup"] = self._cleanup_success()
                else:
                    report["transaction_rollback"] = self._restore_claimed_legacy_targets()
                    report["transaction_cleanup"] = self._cleanup_success()
            return {**report, "installation_id": self.installation_id}
        except (OSError, TimeoutError, ValueError, ProviderError) as exc:
            rollback = self._restore_claimed_legacy_targets() if standalone else {"status": "deferred-to-outer-transaction"}
            cleanup = self._cleanup_success() if standalone else {"status": "deferred-to-outer-transaction"}
            observed = {
                row["provider_id"]: row
                for row in exc.provider_results
            } if isinstance(exc, _LegacyProviderEnsureFailure) else {}
            providers = []
            for provider_id in selected:
                if provider_id in observed:
                    result = dict(observed[provider_id])
                else:
                    result = self._base_result(provider_id)
                    result.update({"status": "install-lease-unavailable", "install_attempted": False, "error": _bounded_failure_diagnostic(exc)})
                providers.append(result)
            return {"status": "failed", "mode": "ensure", "providers": providers, "exit_code": 1, "upgrade_policy": "never", "installation_id": self.installation_id, "transaction_rollback": rollback, "transaction_cleanup": cleanup}
        finally:
            for lease in reversed(leases):
                lease.release()

    def _ensure_locked(self, selected: list[str], *, offline: bool, install_optional: bool) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        failed = False
        legacy_stage_root = self.transaction_root / "legacy-stage"
        marker = _load_json(
            self.transaction_root / TRANSACTION_MARKER,
            "legacy Provider staging journal",
        )
        raw_root_identity = marker.get("legacy_stage_root_identity")
        raw_provider_identities = marker.get("legacy_stage_provider_identities")
        if (
            not isinstance(raw_root_identity, list)
            or len(raw_root_identity) != 2
            or not isinstance(raw_provider_identities, dict)
            or _path_identity(legacy_stage_root)
            != (int(raw_root_identity[0]), int(raw_root_identity[1]))
        ):
            raise ProviderError("legacy Provider staging root has no durable identity")
        legacy_stage_root_identity = (int(raw_root_identity[0]), int(raw_root_identity[1]))
        for provider_id in selected:
            detected = self.detect(provider_id, offline=offline)
            detected.setdefault("required", bool(self.providers[provider_id]["required"]))
            if not detected["required"] and not install_optional:
                if detected["status"] == "present":
                    detected.update({"status": "optional-present", "install_attempted": False, "reason": "optional-provider-not-requested"})
                    results.append(detected)
                    continue
                if detected["status"] in {"missing", "provider-query-failed"}:
                    detected.update({"status": "optional-unavailable", "install_attempted": False, "reason": "optional-provider-not-requested"})
                    results.append(detected)
                    continue
            if detected["status"] == "present":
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
            if not getattr(self, "_begun", False):
                raise ProviderError("legacy Provider install requires the canonical transaction owner")
            staging_root = legacy_stage_root / provider_id
            raw_stage_identity = raw_provider_identities.get(provider_id)
            if (
                not isinstance(raw_stage_identity, list)
                or len(raw_stage_identity) != 2
                or _is_indirect(staging_root)
                or not staging_root.is_dir()
                or _path_identity(staging_root)
                != (int(raw_stage_identity[0]), int(raw_stage_identity[1]))
                or any(staging_root.iterdir())
            ):
                raise ProviderError(f"legacy Provider private staging identity changed: {provider_id}")
            empty_stage_identity = _tree_cleanup_identity(staging_root)
            self._journal_state(
                self._journal_state_name,
                legacy_stage_active={
                    "provider_id": provider_id,
                    "path": str(staging_root),
                    "cleanup_identity": empty_stage_identity,
                },
            )
            plan = self.plan_install(provider_id, staging_root=staging_root)
            error = ""

            def failed_attempt(message: str) -> _LegacyProviderEnsureFailure:
                attempt = dict(detected)
                attempt.update({"status": "install-failed", "install_attempted": True, "error": _bounded_verification_diagnostic(message, 4096)})
                if self._last_install_rollback_status not in {"", "not-recorded"}:
                    attempt["rollback_status"] = self._last_install_rollback_status
                return _LegacyProviderEnsureFailure(attempt["error"], [*results, attempt])

            try:
                try:
                    ok, error = self._execute_plan(provider_id, plan)
                except Exception as install_error:
                    error = _bounded_failure_diagnostic(install_error)
                    raise failed_attempt(error) from install_error
            finally:
                try:
                    if _lexists(staging_root):
                        cleanup_identity = _tree_cleanup_identity(staging_root)
                        self._journal_state(
                            self._journal_state_name,
                            legacy_stage_active={
                                "provider_id": provider_id,
                                "path": str(staging_root),
                                "cleanup_identity": cleanup_identity,
                            },
                        )
                        _remove_tree_exact_manifest(
                            staging_root,
                            cleanup_identity,
                            f"legacy Provider private staging {provider_id}",
                        )
                        self._journal_state(self._journal_state_name, legacy_stage_active=None)
                except Exception as cleanup_error:
                    diagnostic = "private staging cleanup failed: " + _bounded_failure_diagnostic(cleanup_error)
                    raise failed_attempt("; ".join(part for part in (error, diagnostic) if part)) from cleanup_error
            if not ok:
                detected.update({"status": "install-failed", "install_attempted": True, "error": error})
                if self._last_install_rollback_status not in {"", "not-recorded"}:
                    detected["rollback_status"] = self._last_install_rollback_status
                results.append(detected)
                failed = True
                continue
            detect_error = ""
            try:
                verified = self.detect(provider_id, offline=offline)
            except Exception as exc:
                verified = self._base_result(provider_id)
                verified.update({"status": "identity-conflict", "identity_status": "post-install-detect-error"})
                detect_error = f"post-install detect failed: {exc}"
            if verified["status"] != "present":
                rollback_status, rollback_error = self._rollback_pending_install(provider_id)
                verified.update({"status": "post-install-verification-failed", "install_attempted": True, "rollback_status": rollback_status, "error": "; ".join(part for part in [detect_error or "provider remained missing or unverifiable after installer returned success", rollback_error] if part)})
                results.append(verified)
                failed = True
                continue
            verified["status"] = "installed"
            verified["install_attempted"] = True
            results.append(verified)
        if _lexists(legacy_stage_root):
            for child_provider_id, raw_stage_identity in sorted(raw_provider_identities.items()):
                remaining = legacy_stage_root / str(child_provider_id)
                if not _lexists(remaining):
                    continue
                if (
                    not isinstance(raw_stage_identity, list)
                    or len(raw_stage_identity) != 2
                    or any(remaining.iterdir())
                    or not _provider_cache.delete_plain_directory_if_exact(
                        remaining,
                        expected_identity=(int(raw_stage_identity[0]), int(raw_stage_identity[1])),
                        quarantine_token=hashlib.sha256(
                            f"legacy-stage-{child_provider_id}".encode("utf-8")
                        ).hexdigest(),
                    )
                ):
                    raise ProviderError(f"legacy Provider unused staging root changed: {child_provider_id}")
            if any(legacy_stage_root.iterdir()) or not _provider_cache.delete_plain_directory_if_exact(
                legacy_stage_root,
                expected_identity=legacy_stage_root_identity,
                quarantine_token=hashlib.sha256(b"legacy-stage-root").hexdigest(),
            ):
                raise ProviderError("legacy Provider staging root changed before cleanup")
        optional_unavailable = any(item["status"] == "optional-unavailable" for item in results)
        return {"status": "failed" if failed else "ready-with-optional-unavailable" if optional_unavailable else "ready", "mode": "ensure", "providers": results, "exit_code": 1 if failed else 0, "upgrade_policy": "never"}

    def run(self, *, mode: str = "ensure", provider_ids: list[str] | None = None, offline: bool = False) -> dict[str, Any]:
        if self.context.scope == "repo" and mode == "ensure":
            if provider_ids is None:
                return {"status": "skipped-repo-scope", "mode": mode, "providers": [], "exit_code": 0, "reason": "repo scope cannot mutate user-level external providers"}
            unknown = [provider_id for provider_id in provider_ids if provider_id not in self.providers]
            if unknown:
                raise ValueError(f"unknown provider: {unknown[0]}")
            providers = []
            for provider_id in provider_ids:
                result = self._base_result(provider_id)
                result.update({"status": "policy-blocked", "identity_status": "not-evaluated", "install_attempted": False, "reason": "explicit provider ensure cannot mutate user-level dependencies in repo scope"})
                providers.append(result)
            return {"status": "blocked", "mode": mode, "providers": providers, "exit_code": 3, "reason": "explicit provider ensure is incompatible with repo scope"}
        selected = provider_ids or list(_legacy_adapters.DEFAULT_PROVIDER_IDS)
        if mode == "ensure":
            return self.ensure(selected, offline=offline, install_optional=provider_ids is not None)
        unknown = [provider_id for provider_id in selected if provider_id not in self.providers]
        if unknown:
            raise ValueError(f"unknown provider: {unknown[0]}")
        detected = [self.detect(provider_id, offline=offline) for provider_id in selected]
        for provider_id, item in zip(selected, detected):
            item.setdefault("required", bool(self.providers[provider_id]["required"]))
        explicit = provider_ids is not None
        if not explicit:
            for item in detected:
                if item["required"]:
                    continue
                if item["status"] == "present":
                    item.update({"status": "optional-present", "reason": "optional-provider-not-requested"})
                elif item["status"] in {"missing", "provider-query-failed"}:
                    item.update({"status": "optional-unavailable", "reason": "optional-provider-not-requested"})
        blocked_statuses = {"identity-conflict", "policy-blocked", "provider-query-failed"}
        blocked = [item for item in detected if item["status"] in blocked_statuses]
        missing = [item for item in detected if item["status"] not in {"present", "optional-present"} and (explicit or item["required"] or item["status"] in blocked_statuses)]
        optional_unavailable = any(item["status"] == "optional-unavailable" for item in detected)
        if mode == "check":
            return {"status": "blocked" if blocked else "missing" if missing else "ready-with-optional-unavailable" if optional_unavailable else "ready", "mode": mode, "providers": detected, "exit_code": 3 if blocked else 2 if missing else 0}
        if mode == "plan":
            if blocked:
                return {"status": "blocked", "mode": mode, "providers": detected, "plans": [], "exit_code": 3}
            plans = [self.plan_install(item["provider_id"]) for item in missing if item["status"] == "missing"]
            return {"status": "planned" if plans else "ready-with-optional-unavailable" if optional_unavailable else "ready", "mode": mode, "providers": detected, "plans": plans, "exit_code": 0}
        raise ValueError(f"unsupported mode: {mode}")

    def validate_pending(self) -> None:
        for provider_id, ownership in self._pending_install_rollbacks.items():
            if not _install_ownership_matches(ownership):
                raise ProviderError(f"legacy Provider ownership changed before commit: {provider_id}")

    def _publish_legacy_commit(self, report: dict[str, Any]) -> dict[str, Any]:
        # Snapshot the report before the caller attaches this receipt.  Keeping
        # the caller's dictionary here would create a self-reference that the
        # historical JSON facade cannot serialize.
        legacy_report = dict(report)
        rows = []
        for provider_id, ownership in sorted(self._pending_install_rollbacks.items()):
            payload_identity = _filtered_tree_identity(
                ownership.target,
                {_legacy_adapters.INSTALL_TRANSACTION_MARKER},
            )
            intent = self._pending_legacy_claim_intents.get(provider_id)
            if intent is None:
                raise ProviderError(f"legacy Provider claim journal is missing before commit: {provider_id}")
            intent["payload_identity"] = payload_identity
            rows.append(
                {
                    "provider_id": provider_id,
                    "target": str(ownership.target),
                    "payload_identity": payload_identity,
                }
            )
        receipt = {
            "schema_version": "wuyong-legacy-provider-install-receipt/v1",
            "installation_id": self.transaction_id,
            "target_root": str(self.target_root),
            "lock_nonce": self._lock_nonce,
            "status": "success",
            "providers": report.get("providers", []),
            "claims": rows,
            "legacy_report": legacy_report,
            "transaction_payload_identity": _load_json(
                self.transaction_root / TRANSACTION_MARKER,
                "legacy Provider transaction commit journal",
            ).get("transaction_payload_identity"),
            "completed_at": _utc_now(),
        }
        receipt_path = self.managed_root / LEGACY_INSTALL_RECEIPT
        receipt_candidate = self.transaction_root / "legacy-receipt-candidate.json"
        _write_json_atomic_new(receipt_candidate, receipt)
        receipt_identity = _provider_cache.regular_file_cleanup_identity(receipt_candidate)
        previous_identity: dict[str, Any] | None = None
        if _lexists(receipt_path):
            if _is_indirect(receipt_path) or not receipt_path.is_file():
                raise ProviderError("legacy Provider receipt target is indirect or has the wrong type")
            previous_identity = _provider_cache.regular_file_cleanup_identity(receipt_path)
        self._journal_state(
            "legacy-receipt-candidate-ready",
            legacy_receipt_target_identity=receipt_identity,
            legacy_previous_receipt_identity=previous_identity,
        )
        if previous_identity is not None:
            _delete_file_from_durable_identity(
                receipt_path,
                previous_identity,
                "previous legacy Provider commit receipt",
            )
        try:
            _provider_cache.claim_path_no_replace(
                receipt_candidate,
                receipt_path,
                expected_source_identity=(
                    int(receipt_identity["device"]),
                    int(receipt_identity["inode"]),
                ),
            )
        except (OSError, _provider_cache.CacheError) as exc:
            raise ProviderError(f"legacy Provider commit receipt publication failed safely: {exc}") from exc
        if _provider_cache.regular_file_cleanup_identity(receipt_path) != receipt_identity:
            raise ProviderError("legacy Provider commit receipt changed during publication")
        return receipt

    def _restore_claimed_legacy_targets(self) -> dict[str, Any]:
        if self._rollback_result is not None:
            return self._rollback_result
        if self._committed:
            return {"status": "not-applicable-after-commit", "attempt_count": 0, "providers": [], "problems": []}
        rows, problems = [], []
        for provider_id in reversed(list(self._pending_install_rollbacks)):
            status, error = self._rollback_pending_install(provider_id)
            rows.append({"provider_id": provider_id, "status": status, "error": error})
            if status not in {"not-recorded", "completed"}:
                problems.append(f"{provider_id}: {status}: {error}")
        self._rollback_result = {"status": "completed" if not problems else "incomplete", "attempt_count": 1, "providers": rows, "problems": problems}
        return self._rollback_result

    def _release_legacy_claims(self, *, validated: bool = False) -> dict[str, Any]:
        if self._rollback_result is not None:
            raise ProviderError("legacy Provider targets cannot commit after rollback")
        if not validated:
            self.validate_pending()
        pending = list(self._pending_install_rollbacks)
        self._committed = True
        warnings: list[str] = []
        for provider_id in pending:
            ownership = self._pending_install_rollbacks.pop(provider_id)
            try:
                intent = self._pending_legacy_claim_intents.get(provider_id)
                cleanup_identity = intent.get("cleanup_identity") if isinstance(intent, dict) else None
                if not isinstance(cleanup_identity, dict):
                    raise ProviderError("legacy Provider marker has no durable cleanup identity")
                _delete_tree_manifest_file(
                    ownership.target,
                    cleanup_identity,
                    _legacy_adapters.INSTALL_TRANSACTION_MARKER,
                    f"legacy Provider marker {provider_id}",
                )
            except (OSError, ProviderError) as exc:
                warnings.append(f"{provider_id}: ownership marker cleanup deferred: {exc}")
            self._pending_legacy_claim_intents.pop(provider_id, None)
        return {"status": "committed", "providers": pending, "warnings": warnings}


def _legacy_readonly_report(*, scope: str, mode: str, offline: bool) -> dict[str, Any]:
    namespace = argparse.Namespace(home=None, codex_home=None, scope=scope)
    adapter = ExternalDependencyManager(
        _legacy_adapters.load_manifest(),
        _legacy_adapters.build_context(namespace),
    )
    return adapter.run(mode=mode, offline=offline)


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _linux_proc_start_ticks(raw: str) -> str:
    """Parse field 22 without splitting the parenthesized process name."""

    _prefix, separator, suffix = raw.rpartition(")")
    fields = suffix.split() if separator else []
    if len(fields) <= 19 or not fields[19].isdigit():
        raise ValueError("Linux process start identity is malformed")
    return fields[19]


def _inspect_process_start_identity(pid: int) -> tuple[str, str | None]:
    """Return (present|absent|unavailable, start identity)."""

    if pid <= 0:
        return "absent", None
    if os.name == "nt":
        try:
            from ctypes import wintypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.restype = wintypes.HANDLE
            kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
            kernel32.GetProcessTimes.argtypes = (
                wintypes.HANDLE,
                ctypes.POINTER(wintypes.FILETIME),
                ctypes.POINTER(wintypes.FILETIME),
                ctypes.POINTER(wintypes.FILETIME),
                ctypes.POINTER(wintypes.FILETIME),
            )
            kernel32.GetProcessTimes.restype = wintypes.BOOL
            kernel32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
            kernel32.GetExitCodeProcess.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
            ctypes.set_last_error(0)
            handle = kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return ("absent", None) if ctypes.get_last_error() == 87 else ("unavailable", None)
            try:
                exit_code = wintypes.DWORD()
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return "unavailable", None
                if int(exit_code.value) != 259:
                    return "absent", None
                creation = wintypes.FILETIME()
                exit_time = wintypes.FILETIME()
                kernel = wintypes.FILETIME()
                user = wintypes.FILETIME()
                if not kernel32.GetProcessTimes(
                    handle,
                    ctypes.byref(creation),
                    ctypes.byref(exit_time),
                    ctypes.byref(kernel),
                    ctypes.byref(user),
                ):
                    return "unavailable", None
                value = (int(creation.dwHighDateTime) << 32) | int(creation.dwLowDateTime)
                return "present", f"windows-filetime:{value}"
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return "unavailable", None
    proc_stat = Path(f"/proc/{pid}/stat")
    if proc_stat.is_file():
        try:
            ticks = _linux_proc_start_ticks(proc_stat.read_text(encoding="utf-8"))
            return "present", f"linux-start-ticks:{ticks}"
        except (OSError, UnicodeError, ValueError):
            return "unavailable", None
    if sys.platform == "darwin":
        class ProcBsdInfo(ctypes.Structure):
            _fields_ = [
                ("leading", ctypes.c_uint32 * 12),
                ("command", ctypes.c_char * 16),
                ("name", ctypes.c_char * 32),
                ("trailing", ctypes.c_uint32 * 6),
                ("start_seconds", ctypes.c_uint64),
                ("start_microseconds", ctypes.c_uint64),
            ]

        try:
            library = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
            library.proc_pidinfo.argtypes = [
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_uint64,
                ctypes.c_void_p,
                ctypes.c_int,
            ]
            library.proc_pidinfo.restype = ctypes.c_int
            info = ProcBsdInfo()
            size = library.proc_pidinfo(
                pid,
                3,
                0,
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
            if size == ctypes.sizeof(info):
                return (
                    "present",
                    f"macos-start-time:{info.start_seconds}:{info.start_microseconds}",
                )
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                return "absent", None
            except PermissionError:
                return "unavailable", None
            return "unavailable", None
        except OSError:
            return "unavailable", None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return "absent", None
    except PermissionError:
        return "unavailable", None
    except OSError:
        return "unavailable", None
    return "unavailable", None


def _process_start_identity(pid: int) -> str | None:
    status, identity = _inspect_process_start_identity(pid)
    return identity if status == "present" else None


def _canonical_digest(value: Any) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _file_sha256(path: Path) -> str:
    digest, _size = _file_sha256_size(path)
    return digest


def _file_sha256_size(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    return digest.hexdigest(), size


def _atomic_replace(source: Path, target: Path) -> None:
    """Replace atomically while tolerating bounded Windows scanner handle lag."""
    attempts = 24 if os.name == "nt" else 1
    for attempt in range(attempts):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt + 1 >= attempts:
                raise
            time.sleep(0.25)


def _tree_identity(root: Path) -> dict[str, Any]:
    if not root.is_dir() or _is_indirect(root):
        raise ProviderError(f"managed Provider identity root is missing or indirect: {root}")
    rows: list[dict[str, Any]] = []
    total = 0
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        if _is_indirect(path):
            raise ProviderError(f"managed Provider payload contains an indirect path: {path}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise ProviderError(f"managed Provider payload contains a special path: {path}")
        digest, size = _file_sha256_size(path)
        total += size
        rows.append({"path": path.relative_to(root).as_posix(), "bytes": size, "sha256": digest})
        if len(rows) > MAX_ARCHIVE_FILES or total > MAX_ARCHIVE_BYTES:
            raise ProviderError("managed Provider payload exceeds file-count or total-size limits")
    return {"file_count": len(rows), "total_bytes": total, "manifest_digest": _canonical_digest(rows)}


def _tree_cleanup_identity(root: Path, *, provider_roots: tuple[Path, ...] = ()) -> dict[str, Any]:
    """Capture one exact manifest, budgeting validated provider payloads separately."""

    if _is_indirect(root) or not root.is_dir():
        raise ProviderError(f"cleanup identity root is missing or indirect: {root}")
    root_metadata = root.lstat()
    rows: list[dict[str, Any]] = []
    total = 0
    # Only uninstall supplies verified runtime roots. All other files (including
    # metadata and old transactions) share the original single-tree byte limit.
    bytes_by_root = dict.fromkeys((root, *provider_roots), 0)
    for current_raw, directories, files in os.walk(root, topdown=True, followlinks=False):
        current = Path(current_raw)
        owner = next((p for p in provider_roots if current.is_relative_to(p)), root)
        directories.sort()
        for name in directories:
            child = current / name
            if _is_indirect(child) or not child.is_dir():
                raise ProviderError(f"cleanup identity contains an indirect directory: {child}")
            metadata = child.lstat()
            rows.append({
                "path": child.relative_to(root).as_posix(),
                "kind": "directory",
                "device": int(metadata.st_dev),
                "inode": int(metadata.st_ino),
            })
        for name in sorted(files):
            child = current / name
            if _is_indirect(child) or not child.is_file():
                raise ProviderError(f"cleanup identity contains an indirect or special file: {child}")
            cleanup_row = _provider_cache.regular_file_cleanup_identity(child)
            digest = str(cleanup_row["sha256"])
            size = int(cleanup_row["bytes"])
            total += size
            bytes_by_root[owner] += size
            rows.append({
                "path": child.relative_to(root).as_posix(),
                "kind": "file",
                "bytes": size,
                "sha256": digest,
                "device": int(cleanup_row["device"]),
                "inode": int(cleanup_row["inode"]),
            })
        if len(rows) > MAX_ARCHIVE_FILES or bytes_by_root[owner] > MAX_ARCHIVE_BYTES:
            raise ProviderError("cleanup identity exceeds structural limits")
    rows.sort(key=lambda row: (str(row["path"]), str(row["kind"])))
    return {
        "root_identity": [int(root_metadata.st_dev), int(root_metadata.st_ino)],
        "entry_count": len(rows),
        "total_bytes": total,
        "manifest_digest": _canonical_digest(rows),
        "entries": rows,
    }


def _validate_cleanup_manifest(expected: dict[str, Any], label: str) -> None:
    if not isinstance(expected, dict):
        raise ProviderError(f"{label} manifest is missing")
    entries = expected.get("entries")
    root_identity = expected.get("root_identity")
    if (
        set(expected) != {"root_identity", "entry_count", "total_bytes", "manifest_digest", "entries"}
        or not isinstance(root_identity, list) or len(root_identity) != 2
        or not all(type(value) is int for value in root_identity)
        or not isinstance(entries, list)
        or any(not isinstance(row, dict) for row in entries)
        or expected.get("entry_count") != len(entries)
        or expected.get("manifest_digest") != _canonical_digest(entries)
    ):
        raise ProviderError(f"{label} manifest is malformed")
    paths: set[str] = set()
    for row in entries:
        relative = row.get("path")
        kind = row.get("kind")
        keys = {"path", "kind", "device", "inode"}
        if kind == "file":
            keys |= {"bytes", "sha256"}
        if (
            kind not in {"file", "directory"} or set(row) != keys
            or not isinstance(relative, str) or not relative
            or Path(relative).is_absolute() or Path(relative).as_posix() != relative
            or any(part in {"", ".", ".."} for part in relative.split("/"))
            or os.path.normcase(relative) in paths
            or type(row.get("device")) is not int or type(row.get("inode")) is not int
            or (kind == "file" and (
                type(row.get("bytes")) is not int or row["bytes"] < 0
                or not re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256") or ""))
            ))
        ):
            raise ProviderError(f"{label} row is malformed")
        paths.add(os.path.normcase(relative))
    if (
        entries != sorted(entries, key=lambda row: (str(row["path"]), str(row["kind"])))
        or expected.get("total_bytes") != sum(row["bytes"] for row in entries if row["kind"] == "file")
    ):
        raise ProviderError(f"{label} totals are malformed")


def _cleanup_identity_without_subtree(
    manifest: dict[str, Any],
    relative_subtree: str,
) -> dict[str, Any]:
    """Derive the exact residual identity after one pre-registered move."""

    root_identity = manifest.get("root_identity")
    entries = manifest.get("entries")
    prefix = Path(relative_subtree)
    if (
        prefix.is_absolute()
        or not prefix.parts
        or any(part in {"", ".", ".."} for part in prefix.parts)
        or not isinstance(root_identity, list)
        or len(root_identity) != 2
        or not isinstance(entries, list)
    ):
        raise ProviderError("cleanup identity subtree removal is malformed")
    prefix_text = prefix.as_posix()
    kept = [
        dict(row)
        for row in entries
        if isinstance(row, dict)
        and str(row.get("path") or "") != prefix_text
        and not str(row.get("path") or "").startswith(prefix_text + "/")
    ]
    removed = len(entries) - len(kept)
    if removed < 1:
        raise ProviderError("cleanup identity subtree removal did not match an entry")
    kept.sort(key=lambda row: (str(row["path"]), str(row["kind"])))
    return {
        "root_identity": list(root_identity),
        "entry_count": len(kept),
        "total_bytes": sum(int(row.get("bytes", 0)) for row in kept if row.get("kind") == "file"),
        "manifest_digest": _canonical_digest(kept),
        "entries": kept,
    }


def _remove_tree_exact_manifest(root: Path, manifest: dict[str, Any], label: str) -> None:
    """Remove only objects listed in a previously durable cleanup manifest."""

    entries = manifest.get("entries")
    root_identity = manifest.get("root_identity")
    if (
        not isinstance(entries, list)
        or len(entries) != int(manifest.get("entry_count", -1))
        or _canonical_digest(entries) != manifest.get("manifest_digest")
        or not isinstance(root_identity, list)
        or len(root_identity) != 2
        or not all(isinstance(value, int) for value in root_identity)
    ):
        raise ProviderError(f"{label} has no valid durable cleanup identity")
    files = [row for row in entries if isinstance(row, dict) and row.get("kind") == "file"]
    directories = [row for row in entries if isinstance(row, dict) and row.get("kind") == "directory"]
    if len(files) + len(directories) != len(entries):
        raise ProviderError(f"{label} cleanup identity contains an invalid row")
    expected_paths = {str(row.get("path") or "") for row in entries}
    if "" in expected_paths or len(expected_paths) != len(entries):
        raise ProviderError(f"{label} cleanup identity contains duplicate or empty paths")
    for row in sorted(files, key=lambda value: str(value["path"])):
        relative = Path(str(row["path"]))
        if relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts):
            raise ProviderError(f"{label} cleanup file path is unsafe")
        candidate = root / relative
        quarantine = _provider_cache.deletion_quarantine_path(candidate, str(row.get("sha256") or ""))
        if not _lexists(candidate) and not _lexists(quarantine):
            continue
        if not _provider_cache.delete_regular_file_if_exact(
            candidate,
            expected_bytes=int(row.get("bytes", -1)),
            expected_sha256=str(row.get("sha256") or ""),
            expected_identity=(int(row.get("device", -1)), int(row.get("inode", -1))),
        ):
            raise ProviderError(f"{label} file changed before cleanup: {candidate}")
    for row in sorted(directories, key=lambda value: len(Path(str(value["path"])).parts), reverse=True):
        relative = Path(str(row["path"]))
        candidate = root / relative
        token = hashlib.sha256(str(row["path"]).encode("utf-8")).hexdigest()
        quarantine = _provider_cache.directory_deletion_quarantine_path(candidate, token)
        if not _lexists(candidate) and not _lexists(quarantine):
            continue
        if not _provider_cache.delete_plain_directory_if_exact(
            candidate,
            expected_identity=(int(row.get("device", -1)), int(row.get("inode", -1))),
            quarantine_token=token,
        ):
            raise ProviderError(f"{label} directory changed before cleanup: {candidate}")
    token = hashlib.sha256(str(root).encode("utf-8")).hexdigest()
    if not _provider_cache.delete_plain_directory_if_exact(
        root,
        expected_identity=(int(root_identity[0]), int(root_identity[1])),
        quarantine_token=token,
    ):
        raise ProviderError(f"{label} root changed before cleanup: {root}")


def _delete_tree_manifest_file(
    root: Path,
    manifest: dict[str, Any],
    relative_path: str,
    label: str,
) -> None:
    entries = manifest.get("entries")
    matches = [
        row for row in entries or []
        if isinstance(row, dict) and row.get("kind") == "file" and row.get("path") == relative_path
    ]
    if len(matches) != 1:
        raise ProviderError(f"{label} has no unique durable file identity")
    row = matches[0]
    _delete_file_from_durable_identity(root / relative_path, row, label)


def _cleanup_identity_with_file(
    manifest: dict[str, Any],
    relative_path: str,
    source_file: Path | None = None,
    *,
    file_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extend a durable tree identity with one already-created exact file."""

    entries = manifest.get("entries")
    if not isinstance(entries, list) or any(row.get("path") == relative_path for row in entries if isinstance(row, dict)):
        raise ProviderError("cleanup identity cannot add a duplicate file path")
    if file_identity is None:
        if source_file is None:
            raise ProviderError("cleanup identity file source is missing")
        cleanup_row = _provider_cache.regular_file_cleanup_identity(source_file)
        digest = str(cleanup_row["sha256"])
        size = int(cleanup_row["bytes"])
        device, inode = int(cleanup_row["device"]), int(cleanup_row["inode"])
    else:
        digest = str(file_identity.get("sha256") or "")
        size = int(file_identity.get("bytes", -1))
        device = int(file_identity.get("device", -1))
        inode = int(file_identity.get("inode", -1))
        if not re.fullmatch(r"[0-9a-f]{64}", digest) or size < 0 or device < 0 or inode < 0:
            raise ProviderError("cleanup identity file row is malformed")
    new_entries = [dict(row) for row in entries]
    new_entries.append({
        "path": relative_path,
        "kind": "file",
        "bytes": size,
        "sha256": digest,
        "device": device,
        "inode": inode,
    })
    new_entries.sort(key=lambda row: (str(row["path"]), str(row["kind"])))
    result = dict(manifest)
    result.update({
        "entry_count": len(new_entries),
        "total_bytes": int(manifest.get("total_bytes", 0)) + size,
        "manifest_digest": _canonical_digest(new_entries),
        "entries": new_entries,
    })
    return result


def _assert_plain_tree(root: Path, label: str) -> None:
    """Reject indirect/special descendants before recursive owned-tree cleanup."""

    if _is_indirect(root) or not root.is_dir():
        raise ProviderError(f"{label} root is missing, indirect or has the wrong type: {root}")
    count = 0
    for path in root.rglob("*"):
        count += 1
        if count > MAX_ARCHIVE_FILES:
            raise ProviderError(f"{label} exceeds the structural entry limit")
        if _is_indirect(path):
            raise ProviderError(f"{label} contains an indirect path: {path}")
        if not path.is_dir() and not path.is_file():
            raise ProviderError(f"{label} contains a special path: {path}")


def _filtered_tree_identity(root: Path, ignored_names: set[str]) -> dict[str, Any]:
    if not root.is_dir() or _is_indirect(root):
        raise ProviderError(f"managed identity root is missing or indirect: {root}")
    rows: list[dict[str, Any]] = []
    total = 0
    for path in sorted(root.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(root)
        if _is_indirect(path):
            raise ProviderError(f"managed identity contains an indirect path: {path}")
        # Ignored cache/receipt names are excluded only from the digest.  They
        # still participate in the structural safety walk so an ignored name
        # cannot hide a symlink, junction, reparse point or special object.
        if any(part in ignored_names for part in relative.parts):
            continue
        if path.is_dir():
            continue
        if not path.is_file():
            raise ProviderError(f"managed identity contains a special path: {path}")
        digest, size = _file_sha256_size(path)
        total += size
        rows.append({"path": relative.as_posix(), "bytes": size, "sha256": digest})
    return {"file_count": len(rows), "total_bytes": total, "manifest_digest": _canonical_digest(rows)}


def _provider_payload_identity(root: Path) -> dict[str, Any]:
    return _filtered_tree_identity(root, {".wuyong-provider-receipt.json"})


def _skill_payload_identity(root: Path) -> dict[str, Any]:
    return _filtered_tree_identity(root, {".aiskill-managed.json", "__pycache__", ".pytest_cache", ".ruff_cache", "_artifacts", ".DS_Store"})


def _load_json_file(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ProviderError(f"cannot read {label}: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ProviderError(f"{label} must be a JSON object: {path}")
    return value


def _journal_slot_identity_map(payload: dict[str, Any]) -> dict[str, tuple[int, int]]:
    owner = payload.get("immutable_owner")
    rows = owner.get("journal_slot_identities") if isinstance(owner, dict) else None
    if not isinstance(rows, dict) or set(rows) != {TRANSACTION_MARKER, TRANSACTION_JOURNAL_SECONDARY}:
        raise ProviderError("Provider transaction journal has no immutable slot identities")
    result: dict[str, tuple[int, int]] = {}
    for name, row in rows.items():
        if (
            not isinstance(row, list)
            or len(row) != 2
            or not all(isinstance(value, int) for value in row)
        ):
            raise ProviderError("Provider transaction journal slot identity is malformed")
        result[name] = (int(row[0]), int(row[1]))
    return result


def _load_transaction_journal(path: Path, label: str) -> dict[str, Any]:
    slots = (path, path.with_name(TRANSACTION_JOURNAL_SECONDARY))
    candidates: list[tuple[int, Path, dict[str, Any], bytes]] = []
    for slot in slots:
        if not _lexists(slot) or _is_indirect(slot) or not slot.is_file():
            continue
        try:
            raw = slot.read_bytes()
            value = json.loads(raw.decode("utf-8"))
        except Exception:
            # The inactive fixed-identity slot may contain an interrupted
            # in-place write.  The other complete generation remains the
            # recovery authority.
            continue
        if not isinstance(value, dict):
            continue
        generation = value.get("journal_generation")
        if not isinstance(generation, int) or generation < 0:
            continue
        try:
            identities = _journal_slot_identity_map(value)
        except ProviderError:
            continue
        if _path_identity(slot) != identities.get(slot.name):
            continue
        candidates.append((generation, slot, value, raw))
    if not candidates:
        raise ProviderError(f"cannot read {label}: no complete fixed-identity journal slot")
    candidates.sort(key=lambda row: row[0], reverse=True)
    generation, slot, value, _ = candidates[0]
    missing_slots = {candidate.name for candidate in slots if not _lexists(candidate)}
    if missing_slots:
        expected_missing = {
            TRANSACTION_JOURNAL_SECONDARY if slot.name == TRANSACTION_MARKER else TRANSACTION_MARKER
        }
        if value.get("state") != "cleanup-started" or missing_slots != expected_missing:
            raise ProviderError(f"{label} has an incomplete journal slot set outside cleanup")
    if generation > 0:
        previous = value.get("previous_journal")
        expected_previous_name = (
            TRANSACTION_JOURNAL_SECONDARY if slot.name == TRANSACTION_MARKER else TRANSACTION_MARKER
        )
        prior = next(
            (row for row in candidates[1:] if row[0] == generation - 1 and row[1].name == expected_previous_name),
            None,
        )
        if not isinstance(previous, dict):
            raise ProviderError(f"{label} has no predecessor identity")
        if (
            previous.get("slot") != expected_previous_name
            or int(previous.get("generation", -1)) != generation - 1
        ):
            raise ProviderError(f"{label} predecessor generation is invalid")
        if prior is not None:
            prior_raw = prior[3]
            prior_identity = _path_identity(prior[1])
            if (
                previous.get("slot") != expected_previous_name
                or int(previous.get("generation", -1)) != generation - 1
                or int(previous.get("bytes", -1)) != len(prior_raw)
                or str(previous.get("sha256") or "") != hashlib.sha256(prior_raw).hexdigest()
                or (int(previous.get("device", -1)), int(previous.get("inode", -1))) != prior_identity
            ):
                raise ProviderError(f"{label} predecessor identity is invalid")
    value["_journal_slot"] = slot.name
    return value


def _load_json(path: Path, label: str) -> dict[str, Any]:
    if path.name == TRANSACTION_MARKER and (
        _lexists(path) or _lexists(path.with_name(TRANSACTION_JOURNAL_SECONDARY))
    ):
        return _load_transaction_journal(path, label)
    return _load_json_file(path, label)


def _retain_owned_failure_receipts(
    managed_root: Path,
    *,
    prefix: str,
    schema_version: str,
    identifier_field: str,
    target_root: Path,
    keep: int = 3,
) -> None:
    """Bound only receipts that prove they belong to this managed install root.

    Unknown files, directories and links that merely resemble a receipt name
    are deliberately ignored.  The filename, schema, installation root and
    receipt identifier must all agree before an old receipt can be removed.
    """
    if keep < 1:
        raise ProviderError("failure receipt retention must keep at least one receipt")
    del managed_root, prefix, schema_version, identifier_field, target_root
    # A receipt's self-described schema/id/root is not cross-process deletion
    # authority.  Until the canonical transaction journal carries an
    # independently anchored receipt index, retention is deliberately
    # conservative and never removes an existing file.
    return


def _find_forbidden_keys(value: Any, prefix: str = "$") -> list[str]:
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            raw_key = str(key).strip()
            normalized = raw_key.lower()
            compact = re.sub(r"[^a-z0-9]", "", raw_key.casefold())
            if (
                normalized in FORBIDDEN_DATA_KEYS
                or compact in {"shell", "command", "commands", "arbitraryargv"}
                or compact.endswith(("command", "commands", "argv", "script"))
            ):
                found.append(f"{prefix}.{key}")
            found.extend(_find_forbidden_keys(child, f"{prefix}.{key}"))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            found.extend(_find_forbidden_keys(child, f"{prefix}[{index}]"))
    return found


def _indexed_rows(payload: dict[str, Any], label: str) -> dict[str, dict[str, Any]]:
    rows = payload.get("providers")
    if not isinstance(rows, list):
        raise ProviderError(f"{label}.providers must be an array")
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ProviderError(f"{label}.providers contains an invalid row")
        provider_id = row["id"]
        if provider_id in result:
            raise ProviderError(f"{label} contains duplicate provider: {provider_id}")
        result[provider_id] = row
    return result


def _compatibility_rows(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
    rows = payload.get("entries", payload.get("compatibility"))
    if not isinstance(rows, list):
        raise ProviderError("compatibility matrix entries must be an array")
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ProviderError("compatibility matrix contains an invalid row")
        provider_id = str(row.get("provider_id") or "")
        if not provider_id or provider_id in result:
            raise ProviderError(f"compatibility matrix provider is missing or duplicated: {provider_id}")
        result[provider_id] = row
    return result


def _version_tuple_text(value: str) -> tuple[int, ...]:
    match = re.fullmatch(r"\s*(\d+)(?:\.(\d+))?(?:\.(\d+))?\s*", value)
    if match is None:
        raise ProviderError(f"version is not a supported numeric version: {value}")
    return tuple(int(item or 0) for item in match.groups())


def _version_range_contains(version: str, expression: str) -> bool:
    current = _version_tuple_text(version)
    tokens = expression.split()
    if not tokens:
        return False
    for token in tokens:
        match = re.fullmatch(r"(>=|<=|>|<|==)?(\d+(?:\.\d+){0,2})", token)
        if match is None:
            return False
        operator = match.group(1) or "=="
        expected = _version_tuple_text(match.group(2))
        if operator == ">=" and not current >= expected:
            return False
        if operator == "<=" and not current <= expected:
            return False
        if operator == ">" and not current > expected:
            return False
        if operator == "<" and not current < expected:
            return False
        if operator == "==" and not current == expected:
            return False
    return True


def _validate_xerj_artifacts(row: dict[str, Any]) -> None:
    variants = row.get("platform_artifacts")
    if not isinstance(variants, list) or len(variants) != 6:
        raise ProviderError("xerj: a complete six-platform release artifact matrix is required")
    expected_targets = {
        ("macos", "arm64"): "aarch64-apple-darwin",
        ("macos", "x86_64"): "x86_64-apple-darwin",
        ("linux", "arm64"): "aarch64-unknown-linux-musl",
        ("linux", "x86_64"): "x86_64-unknown-linux-musl",
        ("windows", "arm64"): "aarch64-pc-windows-msvc",
        ("windows", "x86_64"): "x86_64-pc-windows-msvc",
    }
    seen: set[tuple[str, str]] = set()
    identity_keys = ("artifact_filename", "artifact_url_or_registry_identity", "artifact_sha256_or_registry_integrity", "artifact_size_bytes")
    default_matches = False
    version = str(row.get("version") or "")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", version):
        raise ProviderError("xerj: release version is malformed")
    if row.get("git_ref") != "v" + version or not re.fullmatch(r"[0-9a-f]{40}", str(row.get("git_commit") or "")):
        raise ProviderError("xerj: release tag and committed source identity are required")
    for variant in variants:
        if not isinstance(variant, dict):
            raise ProviderError("xerj: platform artifact row is malformed")
        key = (str(variant.get("platform") or ""), str(variant.get("architecture") or ""))
        target = expected_targets.get(key)
        extension = ".zip" if key[0] == "windows" else ".tar.gz"
        filename = f"xerj-{version}-{target}{extension}"
        executable = "xerj.exe" if key[0] == "windows" else "xerj"
        relative = str(variant.get("executable_relative_path") or "")
        if (
            target is None or key in seen or variant.get("target") != target
            or variant.get("artifact_filename") != filename
            or variant.get("artifact_url_or_registry_identity") != f"https://github.com/xerj-org/xerj/releases/download/v{version}/{filename}"
            or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(variant.get("artifact_sha256_or_registry_integrity") or ""))
            or type(variant.get("artifact_size_bytes")) is not int
            or not 0 < variant["artifact_size_bytes"] <= MAX_DOWNLOAD_BYTES
            or relative not in {executable, f"xerj-{version}-{target}/{executable}"}
            or not re.fullmatch(r"[0-9a-f]{64}", str(variant.get("executable_sha256") or ""))
            or type(variant.get("executable_size_bytes")) is not int
            or not 0 < variant["executable_size_bytes"] <= MAX_ARCHIVE_BYTES
        ):
            raise ProviderError(f"xerj: invalid locked release artifact for {key[0]}/{key[1]}")
        seen.add(key)
        default_matches |= all(row.get(field) == variant.get(field) for field in identity_keys)
    if seen != set(expected_targets) or not default_matches:
        raise ProviderError("xerj: release matrix/default artifact identity is inconsistent")


def _validate_moli_artifacts(row: dict[str, Any]) -> None:
    """Bind every supported Moli binary to its reviewed GitHub release asset."""
    variants = row.get("platform_artifacts")
    targets = {
        ("macos", "arm64"): "aarch64-apple-darwin",
        ("macos", "x86_64"): "x86_64-apple-darwin",
        ("linux", "arm64"): "aarch64-unknown-linux-gnu",
        ("linux", "x86_64"): "x86_64-unknown-linux-gnu",
        ("windows", "arm64"): "aarch64-pc-windows-msvc",
        ("windows", "x86_64"): "x86_64-pc-windows-msvc",
    }
    if not isinstance(variants, list) or len(variants) != len(targets):
        raise ProviderError("moli: a complete six-platform release artifact matrix is required")
    version = str(row.get("version") or "")
    if (not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", version)
            or row.get("git_ref") != "v" + version
            or not re.fullmatch(r"[0-9a-f]{40}", str(row.get("git_commit") or ""))):
        raise ProviderError("moli: release version/tag and committed source identity are required")
    seen: set[tuple[str, str]] = set()
    identity_keys = ("artifact_filename", "artifact_url_or_registry_identity", "artifact_sha256_or_registry_integrity", "artifact_size_bytes")
    default_matches = False
    for variant in variants:
        if not isinstance(variant, dict):
            raise ProviderError("moli: platform artifact row is malformed")
        key = (str(variant.get("platform") or ""), str(variant.get("architecture") or ""))
        target = targets.get(key)
        extension = ".zip" if key[0] == "windows" else ".tar.gz"
        filename = f"moli-{target}{extension}"
        executable = "moli.exe" if key[0] == "windows" else "moli"
        relative = str(variant.get("executable_relative_path") or "")
        if (target is None or key in seen or variant.get("target") != target
                or variant.get("artifact_filename") != filename
                or variant.get("artifact_url_or_registry_identity") != f"https://github.com/lexmount/moli/releases/download/v{version}/{filename}"
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(variant.get("artifact_sha256_or_registry_integrity") or ""))
                or type(variant.get("artifact_size_bytes")) is not int
                or not 0 < variant["artifact_size_bytes"] <= MAX_DOWNLOAD_BYTES
                or relative not in {executable, f"moli-v{version}-{target}/{executable}"}
                or not re.fullmatch(r"[0-9a-f]{64}", str(variant.get("executable_sha256") or ""))
                or type(variant.get("executable_size_bytes")) is not int
                or not 0 < variant["executable_size_bytes"] <= MAX_ARCHIVE_BYTES):
            raise ProviderError(f"moli: invalid locked release artifact for {key[0]}/{key[1]}")
        seen.add(key)
        default_matches |= all(row.get(field) == variant.get(field) for field in identity_keys)
    if seen != set(targets) or not default_matches:
        raise ProviderError("moli: release matrix/default artifact identity is inconsistent")


def validate_contracts(
    catalog: dict[str, Any], lock: dict[str, Any], compatibility: dict[str, Any],
    *, required_provider_ids: tuple[str, ...] = PROVIDER_IDS,
) -> list[ProviderSpec]:
    expected_schemas = (
        (catalog, "wuyong-provider-catalog/v1", "Provider Catalog"),
        (lock, "wuyong-provider-lock/v1", "Provider Lock"),
        (compatibility, "wuyong-provider-compatibility-matrix/v1", "Compatibility Matrix"),
    )
    for payload, expected, label in expected_schemas:
        if payload.get("schema_version") != expected:
            raise ProviderError(f"{label} schema_version must be {expected}")
    forbidden = _find_forbidden_keys(catalog) + _find_forbidden_keys(lock)
    if forbidden:
        raise ProviderError("Catalog/Lock contains executable command fields: " + ", ".join(forbidden))
    catalog_rows = _indexed_rows(catalog, "provider catalog")
    lock_rows = _indexed_rows(lock, "provider lock")
    compatibility_rows = _compatibility_rows(compatibility)
    missing = [
        provider_id
        for provider_id in required_provider_ids
        if provider_id not in catalog_rows
        or provider_id not in lock_rows
        or provider_id not in compatibility_rows
    ]
    if missing:
        raise ProviderError("required providers missing from Catalog/Lock/Compatibility Matrix: " + ", ".join(missing))
    specs: list[ProviderSpec] = []
    for provider_id in required_provider_ids:
        catalog_row = catalog_rows[provider_id]
        lock_row = lock_rows[provider_id]
        compatible = compatibility_rows[provider_id]
        source_contract = PROVIDER_SOURCE_CONTRACTS[provider_id]
        required_catalog = {
            "display_name",
            "category",
            "official_urls",
            "source_kind",
            "package_identity",
            "capabilities",
            "runtime_kind",
            "minimum_runtime_version",
            "adapter_id",
        }
        absent = sorted(key for key in required_catalog if key not in catalog_row)
        if absent:
            raise ProviderError(f"{provider_id}: Catalog fields missing: {', '.join(absent)}")
        official_urls = catalog_row.get("official_urls")
        if not isinstance(official_urls, list) or source_contract["repository"] not in official_urls:
            raise ProviderError(f"{provider_id}: Catalog does not bind the official source repository")
        if any(
            not isinstance(url, str) or urllib.parse.urlparse(url).scheme != "https"
            for url in official_urls
        ):
            raise ProviderError(f"{provider_id}: Catalog official URLs must use HTTPS")
        package_identity = catalog_row.get("package_identity")
        if (
            catalog_row.get("source_kind") != source_contract["source_kind"]
            or not isinstance(package_identity, dict)
            or package_identity.get("ecosystem") != source_contract["ecosystem"]
            or package_identity.get("name") != source_contract["package"]
        ):
            raise ProviderError(f"{provider_id}: Catalog source/package identity mismatch")
        required_lock = {
            "version",
            "source_repository",
            "git_ref",
            "git_commit",
            "artifact_kind",
            "artifact_url_or_registry_identity",
            "artifact_sha256_or_registry_integrity",
            "adapter_version",
            "runtime_constraints",
        }
        absent = sorted(key for key in required_lock if key not in lock_row)
        if absent:
            raise ProviderError(f"{provider_id}: Lock fields missing: {', '.join(absent)}")
        artifact_identity = str(lock_row.get("artifact_url_or_registry_identity") or "")
        artifact_url = urllib.parse.urlparse(artifact_identity)
        if (
            lock_row.get("source_repository") != source_contract["repository"]
            or lock_row.get("artifact_kind") != source_contract["source_kind"]
            or artifact_url.scheme != "https"
            or artifact_url.hostname != source_contract["artifact_host"]
        ):
            raise ProviderError(f"{provider_id}: Lock source/artifact identity mismatch")
        if provider_id == "xerj":
            _validate_xerj_artifacts(lock_row)
        elif provider_id == "moli":
            _validate_moli_artifacts(lock_row)
        if str(compatible.get("status") or "") not in {"supported", "active", "pass"}:
            raise ProviderError(f"{provider_id}: active lock is not supported by Compatibility Matrix")
        locked_version = str(lock_row.get("version") or "")
        compatible_version = str(compatible.get("provider_version_or_range") or compatible.get("provider_version") or "")
        if compatible_version not in {locked_version, "*"}:
            raise ProviderError(f"{provider_id}: locked version does not match Compatibility Matrix")
        if str(compatible.get("adapter_version") or "") != str(lock_row.get("adapter_version") or ""):
            raise ProviderError(f"{provider_id}: adapter version does not match Compatibility Matrix")
        current_platform = {"win32": "windows", "linux": "linux", "darwin": "macos"}.get(sys.platform, sys.platform)
        supported_platforms = compatible.get("platform")
        if not isinstance(supported_platforms, list) or current_platform not in supported_platforms:
            raise ProviderError(f"{provider_id}: current platform is not supported by Compatibility Matrix")
        locked_platforms = lock_row.get("supported_platforms")
        if (
            not isinstance(locked_platforms, list)
            or not set(locked_platforms).issubset(KNOWN_PLATFORMS)
            or set(locked_platforms) != set(supported_platforms)
        ):
            raise ProviderError(f"{provider_id}: Lock platforms do not match the Compatibility Matrix")
        current_architecture = platform.machine().casefold()
        current_architecture = {"amd64": "x86_64", "x64": "x86_64", "aarch64": "arm64"}.get(
            current_architecture,
            current_architecture,
        )
        supported_architectures = compatible.get("architecture")
        if not isinstance(supported_architectures, list) or current_architecture not in supported_architectures:
            raise ProviderError(f"{provider_id}: current architecture is not supported by Compatibility Matrix")
        locked_architectures = lock_row.get("supported_architectures")
        if (
            not isinstance(locked_architectures, list)
            or not set(locked_architectures).issubset(KNOWN_ARCHITECTURES)
            or set(locked_architectures) != set(supported_architectures)
        ):
            raise ProviderError(f"{provider_id}: Lock architectures do not match the Compatibility Matrix")
        compatible_runtime = compatible.get("runtime")
        locked_runtime = lock_row.get("runtime_constraints")
        if not isinstance(compatible_runtime, dict) or not isinstance(locked_runtime, dict):
            raise ProviderError(f"{provider_id}: runtime compatibility is malformed")
        for runtime_name, constraint in compatible_runtime.items():
            if locked_runtime.get(runtime_name) != constraint:
                raise ProviderError(f"{provider_id}: runtime constraint does not match Compatibility Matrix")
        supported_capabilities = compatible.get("supported_capabilities")
        if not isinstance(supported_capabilities, list) or not set(catalog_row["capabilities"]).issubset(
            set(supported_capabilities)
        ):
            raise ProviderError(f"{provider_id}: Compatibility Matrix omits a Catalog capability")
        if provider_id == "graphify":
            catalog_contract = catalog_row.get("capability_contract")
            compatible_contract = compatible.get("capability_contract")
            if not isinstance(catalog_contract, dict) or catalog_contract != compatible_contract:
                raise ProviderError("graphify: capability contract must be identical in Catalog and Compatibility Matrix")
            required_offline = catalog_contract.get("required_offline")
            required_contract = {
                "code-graph-extraction",
                "document-extraction",
                "markdown-document-extraction",
                "pdf-document-extraction",
                "source-anchored-document-candidates",
            }
            if (
                not isinstance(required_offline, list)
                or len(required_offline) != len(set(required_offline))
                or not required_contract.issubset(set(required_offline))
                or not set(required_offline).issubset(set(supported_capabilities))
            ):
                raise ProviderError("graphify: required_offline capability contract is incomplete or unsupported")
            optional = catalog_contract.get("optional_separately_authorized")
            optional_rows = {
                str(row.get("id") or ""): row
                for row in optional or []
                if isinstance(row, dict)
            }
            semantic = optional_rows.get("model-assisted-semantic-enrichment")
            if (
                not isinstance(optional, list)
                or len(optional_rows) != len(optional)
                or not isinstance(semantic, dict)
                or semantic.get("invocation") != "document-extraction"
                or semantic.get("network_policy") != "separately-authorized"
            ):
                raise ProviderError("graphify: optional semantic enrichment must remain separately authorized")
        wizard_version = (ROOT / "wuyong-task-wizard" / "VERSION").read_text(encoding="utf-8").strip()
        mouse_range = str(compatible.get("mouse_skill_version_or_range") or "")
        if not _version_range_contains(wizard_version, mouse_range):
            raise ProviderError(f"{provider_id}: mouse-skill version is outside the Compatibility Matrix")
        specs.append(ProviderSpec(provider_id, catalog_row, lock_row, compatible))
    return specs


def load_contracts() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[ProviderSpec]]:
    catalog = _load_json(CATALOG_PATH, "provider catalog")
    lock = _load_json(LOCK_PATH, "provider lock")
    compatibility = _load_json(COMPATIBILITY_PATH, "compatibility matrix")
    return catalog, lock, compatibility, validate_contracts(catalog, lock, compatibility)


def _is_indirect(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(info.st_mode):
        return True
    attributes = int(getattr(info, "st_file_attributes", 0))
    return bool(attributes & int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)))


def _lexists(path: Path) -> bool:
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def _assert_within(path: Path, root: Path, label: str) -> Path:
    resolved_root = root.resolve(strict=False)
    resolved = path.resolve(strict=False)
    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise ProviderError(f"{label} escapes managed root: {path}") from exc
    return resolved


def _assert_plain_ancestry(path: Path, stop: Path, label: str) -> None:
    current = path
    stop = stop.resolve(strict=False)
    while True:
        if _lexists(current) and _is_indirect(current):
            raise ProviderError(f"{label} contains a link, junction or reparse point: {current}")
        if current.resolve(strict=False) == stop:
            return
        if current.parent == current:
            raise ProviderError(f"{label} is not below the expected root: {path}")
        current = current.parent


def _assert_plain_existing_ancestry(path: Path, label: str) -> None:
    current = Path(os.path.abspath(path))
    while True:
        if _lexists(current) and _is_indirect(current):
            raise ProviderError(f"{label} contains a link, junction or reparse point: {current}")
        if current.parent == current:
            return
        current = current.parent


def _safe_copy_tree(source: Path, target: Path) -> tuple[int, int]:
    if not source.is_dir() or _is_indirect(source):
        raise ProviderError(f"provider source is missing or indirect: {source}")
    files = 0
    total = 0
    for root, directories, names in os.walk(source, followlinks=False):
        root_path = Path(root)
        if _is_indirect(root_path):
            raise ProviderError(f"provider source contains an indirect directory: {root_path}")
        directories[:] = sorted(item for item in directories if item not in {".git", "__pycache__", ".pytest_cache"})
        relative = root_path.relative_to(source)
        destination = target / relative
        destination.mkdir(parents=True, exist_ok=True)
        for directory in directories:
            candidate = root_path / directory
            if _is_indirect(candidate):
                raise ProviderError(f"provider source contains an indirect directory: {candidate}")
        for name in sorted(names):
            candidate = root_path / name
            if _is_indirect(candidate) or not candidate.is_file():
                raise ProviderError(f"provider source contains a link or special file: {candidate}")
            size = candidate.stat().st_size
            files += 1
            total += size
            if files > MAX_ARCHIVE_FILES or total > MAX_ARCHIVE_BYTES:
                raise ProviderError("provider source exceeds file-count or total-size limits")
            shutil.copy2(candidate, destination / name)
    return files, total


def _restore_path_no_replace(
    source: Path,
    target: Path,
    label: str,
    *,
    expected_file: tuple[int, str, int, int] | None = None,
    expected_tree: dict[str, Any] | None = None,
) -> None:
    """Consume a verified snapshot path through bound, no-replace parents."""

    source = source.expanduser().absolute()
    target = target.expanduser().absolute()
    _assert_plain_existing_ancestry(source, f"{label} source")
    _assert_plain_existing_ancestry(target.parent, f"{label} target parent")
    if not _lexists(source) or _is_indirect(source):
        raise ProviderError(f"{label} source is missing or indirect: {source}")
    if (expected_file is None) == (expected_tree is None):
        raise ProviderError(f"{label} must have exactly one durable source identity")
    if expected_file is not None:
        expected_bytes, expected_sha256, expected_device, expected_inode = expected_file
        if (
            not source.is_file()
            or source.stat().st_size != expected_bytes
            or _file_sha256(source) != expected_sha256
            or _path_identity(source) != (expected_device, expected_inode)
        ):
            raise ProviderError(f"{label} source differs from its durable snapshot identity")
    elif not source.is_dir() or _tree_cleanup_identity(source) != expected_tree:
        raise ProviderError(f"{label} source differs from its durable snapshot identity")
    if _lexists(target):
        raise ProviderError(f"{label} target appeared before no-replace restoration: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    _assert_plain_existing_ancestry(target.parent, f"{label} target parent")
    try:
        expected_source_identity = (
            (expected_file[2], expected_file[3])
            if expected_file is not None
            else (int(expected_tree["root_identity"][0]), int(expected_tree["root_identity"][1]))
        )
        _provider_cache.claim_path_no_replace(
            source,
            target,
            expected_source_identity=expected_source_identity,
        )
    except (OSError, _provider_cache.CacheError) as exc:
        raise ProviderError(f"{label} atomic restoration failed: {exc}") from exc
    if expected_file is not None:
        if (
            not target.is_file()
            or target.stat().st_size != expected_file[0]
            or _file_sha256(target) != expected_file[1]
            or _path_identity(target) != (expected_file[2], expected_file[3])
        ):
            raise ProviderError(f"{label} restored file identity changed during publication")
    elif not target.is_dir() or _tree_cleanup_identity(target) != expected_tree:
        raise ProviderError(f"{label} restored tree identity changed during publication")


def _delete_file_from_durable_identity(path: Path, row: dict[str, Any], label: str) -> None:
    required = ("bytes", "sha256", "device", "inode")
    if any(key not in row for key in required):
        raise ProviderError(f"{label} has no durable file identity")
    if not _provider_cache.delete_regular_file_if_exact(
        path,
        expected_bytes=int(row["bytes"]),
        expected_sha256=str(row["sha256"]),
        expected_identity=(int(row["device"]), int(row["inode"])),
    ):
        raise ProviderError(f"{label} changed before exact cleanup")


def _durable_path_identity(path: Path) -> dict[str, Any]:
    """Describe one path before it can become a restore/cleanup target."""

    if not _lexists(path):
        return {"kind": "absent"}
    if path.is_symlink():
        metadata = path.lstat()
        return {
            "kind": "symlink",
            "device": int(metadata.st_dev),
            "inode": int(metadata.st_ino),
            "link_target": os.readlink(path),
        }
    if _is_indirect(path):
        raise ProviderError(f"durable path identity refuses an indirect object: {path}")
    if path.is_file():
        return {"kind": "file", **_provider_cache.regular_file_cleanup_identity(path)}
    if path.is_dir():
        return {"kind": "directory", "cleanup_identity": _tree_cleanup_identity(path)}
    raise ProviderError(f"durable path identity refuses a special object: {path}")


def _path_matches_durable_identity(path: Path, row: dict[str, Any]) -> bool:
    kind = str(row.get("kind") or "")
    if kind == "absent":
        return not _lexists(path)
    if not _lexists(path):
        return False
    if kind == "file":
        expected = {key: row.get(key) for key in ("bytes", "sha256", "device", "inode")}
        return not _is_indirect(path) and path.is_file() and _provider_cache.regular_file_cleanup_identity(path) == expected
    if kind == "directory":
        expected = row.get("cleanup_identity")
        return isinstance(expected, dict) and not _is_indirect(path) and path.is_dir() and _tree_cleanup_identity(path) == expected
    if kind == "symlink":
        if not path.is_symlink():
            return False
        metadata = path.lstat()
        return (
            (int(metadata.st_dev), int(metadata.st_ino))
            == (int(row.get("device", -1)), int(row.get("inode", -1)))
            and os.readlink(path) == str(row.get("link_target") or "")
        )
    return False


def _remove_path_from_durable_identity(path: Path, row: dict[str, Any], label: str) -> None:
    kind = str(row.get("kind") or "")
    if kind == "absent":
        if _lexists(path):
            raise ProviderError(f"{label} appeared unexpectedly; preserved")
        return
    if kind == "file":
        _delete_file_from_durable_identity(path, row, label)
        return
    if kind == "directory":
        identity = row.get("cleanup_identity")
        if not isinstance(identity, dict):
            raise ProviderError(f"{label} has no durable tree identity")
        _remove_tree_exact_manifest(path, identity, label)
        return
    if kind == "symlink":
        # There is no portable opened-object unlink for a symbolic link in the
        # supported Python baseline.  A restore never deletes one by pathname.
        raise ProviderError(f"{label} symbolic-link cleanup is deferred safely")
    raise ProviderError(f"{label} has an unsupported durable kind")


def _safe_member_path(root: Path, name: str) -> Path:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        raise ProviderError(f"archive member uses an absolute path: {name}")
    parts = [part for part in normalized.split("/") if part not in {"", "."}]
    if any(part == ".." for part in parts):
        raise ProviderError(f"archive member traverses outside extraction root: {name}")
    return _assert_within(root.joinpath(*parts), root, "archive member")


def _extract_archive(archive: Path, target: Path) -> tuple[int, int]:
    target.mkdir(parents=True, exist_ok=False)
    files = 0
    total = 0
    if zipfile.is_zipfile(archive):
        with zipfile.ZipFile(archive) as bundle:
            for member in bundle.infolist():
                output = _safe_member_path(target, member.filename)
                mode = member.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise ProviderError(f"archive contains a symbolic link: {member.filename}")
                if member.is_dir():
                    output.mkdir(parents=True, exist_ok=True)
                    continue
                files += 1
                total += int(member.file_size)
                if files > MAX_ARCHIVE_FILES or total > MAX_ARCHIVE_BYTES:
                    raise ProviderError("archive exceeds file-count or total-size limits")
                output.parent.mkdir(parents=True, exist_ok=True)
                with bundle.open(member) as source, output.open("wb") as destination:
                    shutil.copyfileobj(source, destination, length=1024 * 1024)
    elif tarfile.is_tarfile(archive):
        with tarfile.open(archive, "r:*") as bundle:
            for member in bundle.getmembers():
                output = _safe_member_path(target, member.name)
                if member.issym() or member.islnk() or member.isdev() or member.isfifo():
                    raise ProviderError(f"archive contains a link or special member: {member.name}")
                if member.isdir():
                    output.mkdir(parents=True, exist_ok=True)
                    continue
                if not member.isfile():
                    raise ProviderError(f"archive contains an unsupported member: {member.name}")
                files += 1
                total += int(member.size)
                if files > MAX_ARCHIVE_FILES or total > MAX_ARCHIVE_BYTES:
                    raise ProviderError("archive exceeds file-count or total-size limits")
                extracted = bundle.extractfile(member)
                if extracted is None:
                    raise ProviderError(f"archive member could not be read: {member.name}")
                output.parent.mkdir(parents=True, exist_ok=True)
                with extracted, output.open("wb") as destination:
                    shutil.copyfileobj(extracted, destination, length=1024 * 1024)
    else:
        raise ProviderError(f"unsupported provider artifact: {archive}")
    return files, total


def _download_bounded(url: str, destination: Path) -> None:
    if not url.startswith("https://"):
        raise ProviderError(f"provider artifact URL must use HTTPS: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "mouse-skill-provider-manager/1"})
    total = 0
    with urllib.request.urlopen(request, timeout=30) as response, destination.open("wb") as output:
        while True:
            block = response.read(1024 * 1024)
            if not block:
                break
            total += len(block)
            if total > MAX_DOWNLOAD_BYTES:
                raise ProviderError(f"provider artifact exceeds {MAX_DOWNLOAD_BYTES} bytes")
            output.write(block)


def _run_bounded(
    argv: Iterable[os.PathLike[str] | str],
    *,
    cwd: Path,
    timeout: int = DEFAULT_TIMEOUT_SECONDS,
    env: dict[str, str] | None = None,
    process_started: Any | None = None,
    process_closed: Any | None = None,
) -> CommandResult:
    command = [str(item) for item in argv]
    if not command or not Path(command[0]).is_absolute():
        raise ProviderError("provider subprocess executable must be an absolute path")
    containment_spec = importlib.util.spec_from_file_location(
        "_wuyong_provider_manager_process_containment", PROCESS_CONTAINMENT
    )
    if containment_spec is None or containment_spec.loader is None:
        raise ProviderError(f"process containment owner could not be loaded: {PROCESS_CONTAINMENT}")
    containment = importlib.util.module_from_spec(containment_spec)
    containment_spec.loader.exec_module(containment)
    process = containment.spawn_contained(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if process_started is not None:
        try:
            recorded_process_group = getattr(process, "target_process_group", None)
            recorded_start_identity = getattr(process, "target_start_identity", None)
            if recorded_start_identity is not None:
                if (
                    not isinstance(recorded_start_identity, str)
                    or not recorded_start_identity
                ):
                    raise ProviderError("contained Provider process start identity is malformed")
                process_status, observed_identity = _inspect_process_start_identity(process.pid)
                if process_status == "unavailable":
                    raise ProviderError("contained Provider process identity could not be inspected")
                if process_status == "present" and observed_identity != recorded_start_identity:
                    raise ProviderError("contained Provider process start identity changed during admission")
                process_identity = recorded_start_identity
            else:
                process_status, process_identity = _inspect_process_start_identity(process.pid)
                if process_status != "present" or not process_identity:
                    raise ProviderError("contained Provider process identity could not be recorded")
            process_group = (
                process.pid
                if os.name == "nt"
                else int(recorded_process_group)
                if isinstance(recorded_process_group, int)
                else os.getpgid(process.pid)
            )
            if os.name != "nt" and process_group != process.pid:
                raise ProviderError("contained Provider process did not own its process group")
            process_record = {
                "pid": int(process.pid),
                "process_group": int(process_group),
                "process_start_identity": process_identity,
                "containment": (
                    "windows-job-object-kill-on-close"
                    if os.name == "nt"
                    else "macos-stdin-supervisor-process-group-and-exact-start-time"
                    if sys.platform == "darwin"
                    else "linux-stdin-supervisor-process-group-and-start-ticks"
                ),
            }
            if os.name != "nt":
                supervisor_pid = getattr(process, "supervisor_pid", None)
                if not isinstance(supervisor_pid, int) or supervisor_pid <= 0:
                    raise ProviderError("contained Provider supervisor identity is unavailable")
                supervisor_status, supervisor_start = _inspect_process_start_identity(
                    supervisor_pid
                )
                if supervisor_status != "present" or not supervisor_start:
                    raise ProviderError("contained Provider supervisor start identity is unavailable")
                process_record.update(
                    {
                        "supervisor_pid": int(supervisor_pid),
                        "supervisor_start_identity": supervisor_start,
                    }
                )
            process_started(process_record)
        except BaseException:
            try:
                process.terminate_tree()
                process.wait(timeout=10)
            except BaseException:
                pass
            raise
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    truncated = False

    def drain(name: str, stream: Any) -> None:
        nonlocal truncated
        while True:
            block = stream.read(64 * 1024)
            if not block:
                return
            remaining = MAX_OUTPUT_BYTES - len(buffers[name])
            if remaining > 0:
                buffers[name].extend(block[:remaining])
            if len(block) > remaining:
                truncated = True

    threads = [
        threading.Thread(target=drain, args=("stdout", process.stdout), daemon=True),
        threading.Thread(target=drain, args=("stderr", process.stderr), daemon=True),
    ]
    for thread in threads:
        thread.start()
    timed_out = False
    background_processes_started = False
    try:
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.terminate_tree()
        try:
            returncode = process.wait(timeout=10)
        except subprocess.TimeoutExpired as exc:
            process.kill()
            raise ProviderError("contained Provider process tree did not terminate after timeout") from exc
    finally:
        if not timed_out:
            for thread in threads:
                thread.join(timeout=0.25)
            containment_background = getattr(
                process,
                "background_processes_started",
                None,
            )
            if isinstance(containment_background, bool):
                background_processes_started = containment_background
            elif os.name == "nt":
                job = getattr(process, "_windows_job", None)
                handle = getattr(job, "_handle", None)
                wait_empty = getattr(job, "_wait_empty", None)
                if handle is not None and callable(wait_empty):
                    background_processes_started = not bool(wait_empty(handle, timeout_seconds=0.0))
            else:
                try:
                    os.killpg(process.pid, 0)
                    background_processes_started = True
                except ProcessLookupError:
                    pass
                except PermissionError:
                    background_processes_started = True
            # A contained tree can be empty before its pipe-reader threads
            # finish delivering EOF. Keep their completion check below separate.
            if not isinstance(containment_background, bool) and any(
                thread.is_alive() for thread in threads
            ):
                background_processes_started = True
        try:
            process.terminate_tree()
        except Exception as exc:
            raise ProviderError(f"contained Provider process tree could not be closed: {exc}") from exc
        for thread in threads:
            thread.join(timeout=2)
        if any(thread.is_alive() for thread in threads):
            for stream in (process.stdout, process.stderr):
                if stream is not None:
                    stream.close()
            for thread in threads:
                thread.join(timeout=1)
        if any(thread.is_alive() for thread in threads):
            raise ProviderError("contained Provider output pipes remained open after tree termination")
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()
    result = CommandResult(
        returncode,
        bytes(buffers["stdout"]).decode("utf-8", errors="replace"),
        bytes(buffers["stderr"]).decode("utf-8", errors="replace"),
        truncated,
        timed_out,
        background_processes_started,
    )
    if process_closed is not None:
        process_closed(
            {
                "pid": int(process.pid),
                "tree_closed": True,
                "exit_code": int(result.returncode),
                "timed_out": bool(result.timed_out),
                "truncated": bool(result.truncated),
                "background_processes_started": bool(result.background_processes_started),
            }
        )
    return result


def _create_copy_venv(environment_root: Path, *, cwd: Path) -> None:
    """Create a Provider venv without links to a host Python installation."""
    current_python = Path(sys.executable).resolve(strict=True)
    created = _run_bounded(
        [current_python, "-m", "venv", "--copies", "--without-pip", environment_root],
        cwd=cwd,
        timeout=DEFAULT_TIMEOUT_SECONDS,
    )
    if created.returncode != 0 or created.timed_out:
        raise ProviderError(
            "isolated copy-mode Python environment creation failed: "
            + created.stderr.strip()
        )

    # CPython creates a redundant lib64 -> lib compatibility alias on many
    # 64-bit POSIX hosts even in --copies mode.  It is not required by the
    # Provider runtime, and managed payloads deliberately contain no links.
    lib64 = environment_root / "lib64"
    if lib64.is_symlink():
        target = os.readlink(lib64).replace("\\", "/")
        if target not in {"lib", "./lib"}:
            raise ProviderError(
                f"isolated Python environment created an unexpected lib64 link: {target}"
            )
        lib64.unlink()

    # Fail here, before dependency installation, if the host venv
    # implementation produced any other link, junction or special entry.
    _tree_identity(environment_root)


def _private_install_environment(work_root: Path) -> tuple[dict[str, str], dict[str, Path]]:
    """Return installer state that is wholly owned by one transaction.

    uv and npm otherwise inherit per-user caches and configuration.  Besides
    making installs non-reproducible, that would make the successful install
    receipt's ``global_side_effects=[]`` assertion false.  Keep their writable
    cache, home and temporary state below the Provider's staging work root.
    """
    direct_root = work_root.resolve(strict=True)
    state_root = direct_root / "installer-state"
    paths = {
        "home": state_root / "home",
        "temp": state_root / "temp",
        "uv_cache": state_root / "uv-cache",
        "pip_cache": state_root / "pip-cache",
        "npm_cache": state_root / "npm-cache",
        "xdg_cache": state_root / "xdg-cache",
        "npm_userconfig": state_root / "npmrc",
    }
    for key, path in paths.items():
        if key != "npm_userconfig":
            path.mkdir(parents=True, exist_ok=True)
            _assert_plain_ancestry(path, direct_root, f"private installer {key}")
    environment = dict(os.environ)
    environment.update(
        {
            "HOME": str(paths["home"]),
            "USERPROFILE": str(paths["home"]),
            "TEMP": str(paths["temp"]),
            "TMP": str(paths["temp"]),
            "TMPDIR": str(paths["temp"]),
            "XDG_CACHE_HOME": str(paths["xdg_cache"]),
            "UV_CACHE_DIR": str(paths["uv_cache"]),
            "UV_NO_CONFIG": "1",
            "PIP_CACHE_DIR": str(paths["pip_cache"]),
            "PIP_CONFIG_FILE": os.devnull,
            "npm_config_cache": str(paths["npm_cache"]),
            "npm_config_userconfig": str(paths["npm_userconfig"]),
            "npm_config_update_notifier": "false",
            "npm_config_fund": "false",
            "npm_config_audit": "false",
        }
    )
    return environment, paths


def _uv_command(uv: Path, cache: Path, *arguments: os.PathLike[str] | str) -> list[Path | str]:
    # uv's persistent sdist cache contains directory symlinks on POSIX. Let uv
    # own and retire its operation-local cache below the private TMPDIR before
    # the transaction records its strict, link-free cleanup inventory. Frozen
    # artifacts supplied by --find-links remain available in offline mode.
    return [uv, "--cache-dir", cache, "--no-cache", *arguments]


def _npm_command(npm: Path, cache: Path, *arguments: os.PathLike[str] | str) -> list[Path | str]:
    return [npm, *arguments, "--cache", cache]


def _runtime_version(executable: Path) -> tuple[int, ...]:
    result = _run_bounded([executable, "--version"], cwd=ROOT, timeout=20)
    if result.returncode != 0:
        raise ProviderError(f"runtime version check failed: {executable}: {result.stderr.strip()}")
    match = re.search(r"(\d+)(?:\.(\d+))?(?:\.(\d+))?", result.stdout + result.stderr)
    if match is None:
        raise ProviderError(f"runtime version was not parseable: {executable}")
    return tuple(int(item or 0) for item in match.groups())


def _resolve_node() -> Path:
    name = "node.exe" if os.name == "nt" else "node"
    candidate = shutil.which(name) or shutil.which("node")
    if not candidate:
        raise ProviderError("Node.js >=20 <25 is required for CodeGraph and Archify")
    path = Path(candidate).resolve(strict=True)
    version = _runtime_version(path)
    if version < (20, 0, 0) or version >= (25, 0, 0):
        raise ProviderError(f"Node.js version must be >=20 <25; found {version} at {path}")
    return path


def _resolve_target_root(scope: str, explicit: str | None) -> Path | None:
    if explicit:
        return Path(os.path.abspath(Path(explicit).expanduser()))
    if scope == "repo":
        return None
    if scope == "user":
        configured = os.environ.get("AISKILL_SKILLS_ROOT")
        if configured:
            return Path(os.path.abspath(Path(configured).expanduser()))
        home = os.environ.get("USERPROFILE") or os.environ.get("HOME")
        if not home:
            raise ProviderError("AISKILL_SKILLS_ROOT or a user home directory is required")
        return Path(os.path.abspath(Path(home) / ".agents" / "skills"))
    if scope == "claude-home":
        configured = os.environ.get("CLAUDE_CONFIG_DIR")
        if configured:
            return Path(os.path.abspath(Path(configured).expanduser() / "skills"))
        home = os.environ.get("USERPROFILE") or os.environ.get("HOME")
        if not home:
            raise ProviderError("CLAUDE_CONFIG_DIR or a user home directory is required")
        return Path(os.path.abspath(Path(home) / ".claude" / "skills"))
    if scope == "gemini-home":
        configured = os.environ.get("GEMINI_CLI_HOME")
        if configured:
            return Path(os.path.abspath(Path(configured).expanduser() / "skills"))
        home = os.environ.get("USERPROFILE") or os.environ.get("HOME")
        if not home:
            raise ProviderError("GEMINI_CLI_HOME or a user home directory is required")
        return Path(os.path.abspath(Path(home) / ".gemini" / "skills"))
    if scope == "codex-home":
        configured = os.environ.get("CODEX_HOME")
        if configured:
            return Path(os.path.abspath(Path(configured).expanduser() / "skills"))
        home = os.environ.get("USERPROFILE") or os.environ.get("HOME")
        if not home:
            raise ProviderError("CODEX_HOME or a user home directory is required")
        return Path(os.path.abspath(Path(home) / ".codex" / "skills"))
    raise ProviderError(f"Unsupported --scope: {scope}")


def _artifact_identity(spec: ProviderSpec) -> dict[str, Any]:
    try:
        return _provider_cache.selected_artifact(spec.lock)
    except _provider_cache.CacheError as exc:
        raise ProviderError(f"{spec.provider_id}: {exc}") from exc


def _artifact_from_cache(spec: ProviderSpec, cache: Path) -> Path:
    identity = _artifact_identity(spec)
    explicit = str(identity.get("cache_filename") or "")
    artifact_filename = str(identity.get("artifact_filename") or "")
    names = [name for name in (explicit, artifact_filename) if name]
    names.extend([
        f"{spec.provider_id}-{spec.version}.zip",
        f"{spec.provider_id}-{spec.version}.tar.gz",
        f"{spec.provider_id}-{spec.version}.tgz",
        f"{spec.provider_id}-{spec.version}.whl",
    ])
    for name in names:
        if not name:
            continue
        if (
            name in {".", ".."}
            or "/" in name
            or "\\" in name
            or re.match(r"^[A-Za-z]:", name)
            or Path(name).name != name
        ):
            raise ProviderError(
                f"offline cache artifact filename is not portable: {name}"
            )
        candidate = cache / name
        if candidate.is_file() and not _is_indirect(candidate):
            return candidate.resolve(strict=True)
    raise ProviderError(f"offline cache is missing the locked artifact for {spec.provider_id}")


def _controlled_cache_view(
    cache_root: Path,
    lock: dict[str, Any],
    destination: Path,
    *,
    materialization_nonce: str | None = None,
    expected_cache_id: str | None = None,
    expected_manifest_digest: str | None = None,
    identity_callback: Any | None = None,
) -> tuple[Path, dict[str, Any]]:
    try:
        result = _provider_cache.materialize(
            cache_root,
            lock,
            destination,
            materialization_nonce=materialization_nonce,
            expected_cache_id=expected_cache_id,
            expected_manifest_digest=expected_manifest_digest,
            identity_callback=identity_callback,
        )
    except _provider_cache.CacheError as exc:
        raise ProviderError(str(exc)) from exc
    return destination, result


def _provider_target(managed_root: Path, spec: ProviderSpec) -> Path:
    # Keep the existing Archify physical location for one compatibility cycle.
    # Every versioned Python/npm Provider uses the shorter Provider+Lock name.
    if spec.provider_id == "archify":
        return managed_root / "archify"
    return managed_root / "providers" / spec.physical_directory


def _provider_backup_relative(spec: ProviderSpec) -> Path:
    return Path("providers") / ("archify" if spec.provider_id == "archify" else spec.physical_directory)


def _is_canonical_provider_relative(relative_parts: tuple[str, ...], provider_id: str) -> bool:
    if provider_id == "archify":
        return relative_parts == (MANAGED_DIRECTORY, "archify")
    new_layout = (
        len(relative_parts) == 3
        and relative_parts[:2] == (MANAGED_DIRECTORY, "providers")
        and re.fullmatch(re.escape(provider_id) + r"-[0-9a-f]{10}", relative_parts[2]) is not None
    )
    # One-cycle read/rollback compatibility for the prior versioned nesting.
    old_layout = (
        len(relative_parts) == 4
        and relative_parts[:3] == (MANAGED_DIRECTORY, "providers", provider_id)
    )
    return new_layout or old_layout


def _archive_member_path_lengths(path: Path) -> list[int]:
    """Read archive names only; extraction still uses the stricter archive validator."""

    result: list[int] = []
    try:
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as archive:
                result.extend(len(item.filename.replace("/", os.sep)) for item in archive.infolist())
        elif tarfile.is_tarfile(path):
            with tarfile.open(path, "r:*") as archive:
                result.extend(len(item.name.replace("/", os.sep)) for item in archive.getmembers())
    except (OSError, tarfile.TarError, zipfile.BadZipFile) as exc:
        raise ProviderError(f"cannot inspect locked archive paths: {path}: {exc}") from exc
    return result


def _windows_relative_path_budget(
    specs: list[ProviderSpec],
    *,
    prepared_root: Path | None,
    cache_manifest: dict[str, Any] | None,
) -> dict[str, int]:
    """Calculate final payload maxima from actual prepared/cache artifacts."""

    # Audited lower bounds cover generated venv metadata and CodeGraph's
    # platform package even when online artifacts do not exist until Stage.
    maxima = {
        "graphify": max(
            (len(f"venv/Lib/site-packages/graphifyy-{spec.version}.dist-info/entry_points.txt")
             for spec in specs if spec.provider_id == "graphify"),
            default=len("venv/Lib/site-packages/graphifyy-0.9.102.dist-info/entry_points.txt"),
        ),
        "code-review-graph": len("venv/Lib/site-packages/code_review_graph-2.3.9.dist-info/entry_points.txt"),
        "codegraph": len("node_modules/@colbymchenry/codegraph-win32-x64/lib/kernel/codegraph-kernel.node"),
        "archify": len("benchmarks/ordinary-model-floor/results/2026-07-26-pi-three-models-quality-first.json"),
        "xerj": len("bin/xerj.exe"),
        "moli": len("licenses/Chromium-BSD-3-Clause.txt"),
    }
    if prepared_root is not None:
        for spec in specs:
            root = prepared_root / spec.provider_id
            if root.is_dir():
                observed = [len(path.relative_to(root).as_posix().replace("/", os.sep)) for path in root.rglob("*")]
                maxima[spec.provider_id] = max([maxima[spec.provider_id], *observed])
    if cache_manifest is not None:
        cache_root = Path(str(cache_manifest["cache_root"]))
        for logical, row in cache_manifest["logical_index"].items():
            if not (str(logical).startswith("artifacts/") or str(logical).startswith("python-artifacts/")):
                continue
            digest = str(row["object_sha256"])
            archive = cache_root / "objects" / "sha256" / digest[:2] / digest
            member_lengths = _archive_member_path_lengths(archive)
            if not member_lengths:
                continue
            if str(logical).startswith("python-artifacts/"):
                for provider_id in ("graphify", "code-review-graph"):
                    maxima[provider_id] = max(maxima[provider_id], len("venv/Lib/site-packages/") + max(member_lengths))
            else:
                filename = Path(str(logical)).name
                for spec in specs:
                    if filename != str(_artifact_identity(spec).get("artifact_filename") or ""):
                        continue
                    prefix = "venv/Lib/site-packages/" if spec.provider_id in {"graphify", "code-review-graph"} else ""
                    maxima[spec.provider_id] = max(maxima[spec.provider_id], len(prefix) + max(member_lengths))
    return maxima


def _preflight_windows_path_budget(
    target_root: Path,
    specs: list[ProviderSpec],
    *,
    prepared_root: Path | None,
    cache_manifest: dict[str, Any] | None,
) -> dict[str, Any]:
    if os.name != "nt":
        return {"status": "not-applicable", "platform": os.name}
    maxima = _windows_relative_path_budget(
        specs,
        prepared_root=prepared_root,
        cache_manifest=cache_manifest,
    )
    candidates: list[tuple[str, int, str]] = []
    for spec in specs:
        final_root = _provider_target(target_root / MANAGED_DIRECTORY, spec)
        final_length = len(str(final_root)) + 1 + maxima[spec.provider_id]
        stage_root = target_root / MANAGED_DIRECTORY / ".transaction-000000000000" / "s" / spec.stage_directory / "payload"
        stage_length = len(str(stage_root)) + 1 + maxima[spec.provider_id]
        candidates.extend(
            [
                (spec.provider_id, final_length, "final"),
                (spec.provider_id, stage_length, "stage"),
            ]
        )
        if spec.provider_id == "graphify" and prepared_root is None:
            # Locked Graphify uses schema-2 SHA-256 AST cache names;
            # CPython mkstemp adds an eight-character atomic-write nonce.
            verification_cache = (
                stage_root.parent / "verification-state" / "capability-fixture"
                / "state" / "graphify-out" / "cache" / "ast" / f"v{spec.version}-s2"
            )
            candidates.extend([
                (spec.provider_id, len(str(verification_cache / ("0" * 64 + ".json"))), "stage"),
                (spec.provider_id, len(str(verification_cache / ("0" * 64 + "." + "0" * 8 + ".tmp"))), "stage"),
            ])
    provider_id, longest, phase = max(candidates, key=lambda row: row[1])
    if longest > WINDOWS_PROVIDER_PATH_BUDGET:
        raise ProviderError(
            "windows-path-budget-exceeded: Provider preflight requires "
            f"{longest} characters for {provider_id} ({phase}); supported audited budget is "
            f"{WINDOWS_PROVIDER_PATH_BUDGET}. Choose a shorter Skill install root; no target data was written."
        )
    return {
        "status": "pass",
        "limit": WINDOWS_PROVIDER_PATH_BUDGET,
        "longest": longest,
        "provider_id": provider_id,
        "phase": phase,
        "relative_maxima": maxima,
    }


def _obtain_artifact(spec: ProviderSpec, download_root: Path, offline_cache: Path | None) -> Path:
    locked = _artifact_identity(spec)
    if offline_cache is not None:
        artifact = _artifact_from_cache(spec, offline_cache)
    else:
        identity = str(locked.get("artifact_url_or_registry_identity") or "")
        if not identity.startswith("https://"):
            raise ProviderError(f"{spec.provider_id}: active lock has no fixed HTTPS artifact URL")
        locked_filename = str(locked.get("artifact_filename") or "")
        if not locked_filename or Path(locked_filename).name != locked_filename:
            raise ProviderError(f"{spec.provider_id}: active lock requires a portable artifact_filename")
        artifact = download_root / locked_filename
        _download_bounded(identity, artifact)
    expected = str(locked.get("artifact_sha256_or_registry_integrity") or "")
    locked_size = locked.get("artifact_size_bytes")
    if isinstance(locked_size, int) and locked_size >= 0 and artifact.stat().st_size != locked_size:
        raise ProviderError(f"{spec.provider_id}: artifact size mismatch")
    if expected.startswith("sha256:"):
        actual = _file_sha256(artifact)
        if actual != expected.removeprefix("sha256:"):
            raise ProviderError(f"{spec.provider_id}: artifact SHA-256 mismatch")
    elif re.fullmatch(r"[0-9a-f]{64}", expected):
        if _file_sha256(artifact) != expected:
            raise ProviderError(f"{spec.provider_id}: artifact SHA-256 mismatch")
    elif expected.startswith("sha512-"):
        digest = hashlib.sha512(artifact.read_bytes()).digest()
        try:
            locked = base64.b64decode(expected.removeprefix("sha512-"), validate=True)
        except ValueError as exc:
            raise ProviderError(f"{spec.provider_id}: registry integrity is malformed") from exc
        if digest != locked:
            raise ProviderError(f"{spec.provider_id}: npm registry integrity mismatch")
    else:
        raise ProviderError(f"{spec.provider_id}: downloadable artifact requires a fixed SHA-256")
    return artifact


def _single_package_root(extracted: Path) -> Path:
    children = [item for item in extracted.iterdir()]
    if len(children) == 1 and children[0].is_dir() and not _is_indirect(children[0]):
        return children[0]
    return extracted


def _validate_archify_worktree(package_root: Path, spec: ProviderSpec) -> None:
    identity = spec.lock.get("worktree_identity")
    if not isinstance(identity, dict):
        raise ProviderError("archify: locked worktree identity is missing")
    manifest_relative = str(identity.get("snapshot_manifest") or "")
    manifest_path = _assert_within(ROOT / manifest_relative, ROOT, "Archify snapshot manifest")
    manifest = _load_json(manifest_path, "Archify snapshot manifest")
    snapshot = manifest.get("snapshot")
    rows = snapshot.get("files") if isinstance(snapshot, dict) else None
    if not isinstance(rows, list):
        raise ProviderError("archify: snapshot file identity is malformed")
    expected_paths: set[str] = set()
    expected_total = 0
    for row in rows:
        if not isinstance(row, dict):
            raise ProviderError("archify: snapshot contains an invalid file identity")
        relative = str(row.get("path") or "")
        candidate = _assert_within(package_root / relative, package_root, "Archify worktree file")
        if not relative or relative in expected_paths or not candidate.is_file() or _is_indirect(candidate):
            raise ProviderError(f"archify: worktree file identity mismatch: {relative}")
        content = candidate.read_bytes()
        expected_size = int(row.get("bytes", -1))
        git_blob_sha1 = hashlib.sha1(f"blob {len(content)}\0".encode("ascii") + content).hexdigest()
        if len(content) != expected_size or git_blob_sha1 != str(row.get("sha1") or ""):
            raise ProviderError(f"archify: worktree file digest mismatch: {relative}")
        expected_paths.add(relative)
        expected_total += len(content)
    actual_files = {
        item.relative_to(package_root).as_posix()
        for item in package_root.rglob("*")
        if item.is_file()
    }
    actual_directories = sum(1 for item in package_root.rglob("*") if item.is_dir())
    if actual_files != expected_paths:
        raise ProviderError("archify: worktree file set mismatch")
    if len(actual_files) != int(identity.get("file_count", -1)) or expected_total != int(identity.get("total_bytes", -1)):
        raise ProviderError("archify: worktree size/count identity mismatch")
    if actual_directories != int(identity.get("directory_count", -1)):
        raise ProviderError("archify: worktree directory identity mismatch")
    dependency = spec.lock.get("dependency_lock")
    if not isinstance(dependency, dict):
        raise ProviderError("archify: dependency lock identity is missing")
    locked_dependency = _assert_within(
        package_root / str(dependency.get("upstream_repository_path") or ""),
        package_root,
        "Archify dependency lock",
    )
    if not locked_dependency.is_file() or _file_sha256(locked_dependency) != str(dependency.get("sha256") or ""):
        raise ProviderError("archify: dependency lock digest mismatch")


def _prepared_provider(spec: ProviderSpec, prepared_root: Path, payload: Path) -> tuple[Path, Path | None, dict[str, Any]]:
    source = prepared_root / spec.provider_id
    metadata_path = source / "provider-package.json"
    metadata = _load_json(metadata_path, f"prepared {spec.provider_id} metadata")
    if metadata.get("schema_version") != "wuyong-prepared-provider/v1":
        raise ProviderError(f"{spec.provider_id}: prepared package schema mismatch")
    if metadata.get("provider_id") != spec.provider_id or str(metadata.get("version")) != spec.version:
        raise ProviderError(f"{spec.provider_id}: prepared package identity mismatch")
    expected_revision = str(spec.lock.get("git_commit") or "")
    if expected_revision and metadata.get("source_revision") != expected_revision:
        raise ProviderError(f"{spec.provider_id}: prepared source revision mismatch")
    _safe_copy_tree(source, payload)
    executable = _assert_within(payload / str(metadata.get("executable") or ""), payload, "prepared executable")
    if not executable.is_file() or _is_indirect(executable):
        raise ProviderError(f"{spec.provider_id}: prepared executable is unavailable")
    interpreter_kind = str(metadata.get("interpreter") or "")
    if interpreter_kind == "python":
        interpreter = Path(sys.executable).resolve(strict=True)
    elif interpreter_kind == "node":
        interpreter = _resolve_node()
    elif interpreter_kind == "direct":
        interpreter = None
    else:
        raise ProviderError(f"{spec.provider_id}: prepared interpreter is unsupported")
    library_relative = str(metadata.get("library_entry") or "")
    if library_relative:
        library_entry = _assert_within(payload / library_relative, payload, "prepared library entry")
        expected_library_sha256 = str(metadata.get("library_entry_sha256") or "")
        if (
            not library_entry.is_file()
            or _is_indirect(library_entry)
            or not re.fullmatch(r"[0-9a-f]{64}", expected_library_sha256)
            or _file_sha256(library_entry) != expected_library_sha256
        ):
            raise ProviderError(f"{spec.provider_id}: prepared library entry identity mismatch")
    return executable, interpreter, metadata


def _archive_provider(
    spec: ProviderSpec,
    artifact: Path,
    work_root: Path,
    payload: Path,
    node: Path,
    offline_cache: Path | None,
) -> tuple[Path, Path | None, dict[str, Any]]:
    extracted = work_root / "extracted"
    files, total = _extract_archive(artifact, extracted)
    package_root = _single_package_root(extracted)
    if spec.provider_id == "moli":
        locked = _artifact_identity(spec)
        binary = _assert_within(extracted / str(locked["executable_relative_path"]), extracted, "Moli release executable")
        if (not binary.is_file() or _is_indirect(binary)
                or binary.stat().st_size != locked["executable_size_bytes"]
                or _file_sha256(binary) != locked["executable_sha256"]):
            raise ProviderError("moli: locked release executable identity mismatch")
        # Preserve the complete reviewed distribution, including adjacent
        # resources and third-party notices, rather than selecting one binary.
        for name in ("LICENSE-APACHE", "LICENSE-MIT", "README.md", "license-metadata.json", "RELEASING.md"):
            required = binary.parent / name
            if not required.is_file() or _is_indirect(required):
                raise ProviderError(f"moli: release must retain {name}")
        if not (binary.parent / "licenses").is_dir() or _is_indirect(binary.parent / "licenses"):
            raise ProviderError("moli: release must retain third-party license notices")
        _safe_copy_tree(binary.parent, payload)
        executable = payload / binary.name
        if os.name != "nt":
            executable.chmod(0o755)
        return executable, None, {
            "archive_files": files, "archive_bytes": total,
            "release_target": locked["target"],
            "executable_sha256": locked["executable_sha256"],
            "executable_size_bytes": locked["executable_size_bytes"],
            "artifact_sha256": _file_sha256(artifact),
            "distribution_resources": "complete-reviewed-release-tree",
        }
    if spec.provider_id == "xerj":
        locked = _artifact_identity(spec)
        binary = _assert_within(extracted / str(locked["executable_relative_path"]), extracted, "XERJ release executable")
        if (
            not binary.is_file() or _is_indirect(binary)
            or binary.stat().st_size != locked["executable_size_bytes"]
            or _file_sha256(binary) != locked["executable_sha256"]
        ):
            raise ProviderError("xerj: locked release executable identity mismatch")
        license_path = binary.parent / "LICENSE"
        readme_path = binary.parent / "README.md"
        if not license_path.is_file() or _is_indirect(license_path) or not readme_path.is_file() or _is_indirect(readme_path):
            raise ProviderError("xerj: release must retain its license and README")
        payload.mkdir(parents=True, exist_ok=False)
        (payload / "bin").mkdir()
        executable = payload / "bin" / binary.name
        shutil.copy2(binary, executable)
        if os.name != "nt":
            executable.chmod(0o755)
        shutil.copy2(license_path, payload / "LICENSE")
        shutil.copy2(readme_path, payload / "README.md")
        return executable, None, {
            "archive_files": files, "archive_bytes": total,
            "release_target": locked["target"],
            "executable_sha256": locked["executable_sha256"],
            "executable_size_bytes": locked["executable_size_bytes"],
            "artifact_sha256": _file_sha256(artifact),
        }
    if spec.provider_id in {"graphify", "code-review-graph"}:
        uv_value = shutil.which("uv.exe" if os.name == "nt" else "uv") or shutil.which("uv")
        if not uv_value:
            raise ProviderError(f"{spec.provider_id}: uv is required for frozen Python installation")
        uv = Path(uv_value).resolve(strict=True)
        install_environment, install_paths = _private_install_environment(work_root)
        lock_root = ROOT / "external-projects" / "locks" / spec.provider_id
        pyproject = lock_root / "pyproject.toml"
        uv_lock = lock_root / "uv.lock"
        if not pyproject.is_file() or not uv_lock.is_file():
            raise ProviderError(f"{spec.provider_id}: checked-in pyproject.toml and uv.lock are required")
        dependency = spec.lock.get("dependency_lock")
        if not isinstance(dependency, dict) or dependency.get("frozen_mode_required") is not True:
            raise ProviderError(f"{spec.provider_id}: frozen dependency lock is not active")
        locked_sha = str(dependency.get("sha256") or "")
        if locked_sha and _file_sha256(uv_lock) != locked_sha:
            raise ProviderError(f"{spec.provider_id}: checked-in uv.lock digest mismatch")
        payload.mkdir(parents=True, exist_ok=False)
        environment_root = payload / "venv"
        requirements = work_root / "requirements.locked.txt"
        extras: list[str] = []
        if spec.provider_id == "graphify":
            extras = ["pdf", "office", "chinese"]
        export_argv: list[Path | str] = _uv_command(
            uv,
            install_paths["uv_cache"],
            "export",
            "--frozen",
            "--no-header",
            "--no-dev",
            "--no-emit-project",
            "--project",
            lock_root,
            "--output-file",
            requirements,
        )
        for extra in extras:
            export_argv.extend(["--extra", extra])
        exported = _run_bounded(export_argv, cwd=lock_root, env=install_environment)
        if exported.returncode != 0 or exported.timed_out or not requirements.is_file():
            raise ProviderError(f"{spec.provider_id}: frozen uv export failed: {exported.stderr.strip()}")
        canonical_requirements = lock_root / "requirements.locked.txt"
        _assert_plain_existing_ancestry(canonical_requirements, f"{spec.provider_id} canonical requirements")
        if (
            _is_indirect(canonical_requirements)
            or not canonical_requirements.is_file()
            or requirements.read_bytes() != canonical_requirements.read_bytes()
        ):
            raise ProviderError(
                f"{spec.provider_id}: frozen uv export does not match the checked-in requirements projection"
            )
        _create_copy_venv(environment_root, cwd=work_root)
        environment_python = environment_root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        install_deps: list[Path | str] = _uv_command(
            uv,
            install_paths["uv_cache"],
            "pip",
            "install",
            "--link-mode",
            "copy",
            "--python",
            environment_python,
            "--require-hashes",
            "--no-deps",
            "-r",
            requirements,
        )
        if offline_cache is not None:
            install_deps.extend(["--offline", "--find-links", offline_cache])
        installed = _run_bounded(
            install_deps,
            cwd=work_root,
            timeout=DEFAULT_TIMEOUT_SECONDS,
            env=install_environment,
        )
        if installed.returncode != 0 or installed.timed_out:
            raise ProviderError(f"{spec.provider_id}: frozen dependency installation failed: {installed.stderr.strip()}")
        wheel_install = _run_bounded(
            _uv_command(
                uv,
                install_paths["uv_cache"],
                "pip",
                "install",
                "--link-mode",
                "copy",
                "--python",
                environment_python,
                "--no-deps",
                artifact,
            ),
            cwd=work_root,
            timeout=DEFAULT_TIMEOUT_SECONDS,
            env=install_environment,
        )
        if wheel_install.returncode != 0 or wheel_install.timed_out:
            raise ProviderError(f"{spec.provider_id}: locked wheel installation failed: {wheel_install.stderr.strip()}")
        executable_name = "graphify" if spec.provider_id == "graphify" else "code-review-graph"
        generated_console = environment_root / (f"Scripts/{executable_name}.exe" if os.name == "nt" else f"bin/{executable_name}")
        if not generated_console.is_file():
            raise ProviderError(f"{spec.provider_id}: console entry point is missing")
        distribution = "graphifyy" if spec.provider_id == "graphify" else "code-review-graph"
        metadata_check = _run_bounded(
            [environment_python, "-c", f"import importlib.metadata as m; assert m.version({distribution!r}) == {spec.version!r}"],
            cwd=payload,
            timeout=30,
        )
        if metadata_check.returncode != 0:
            raise ProviderError(f"{spec.provider_id}: installed distribution identity mismatch")
        # Virtual-environment console scripts embed their creation path and are
        # not relocatable.  The managed executable is therefore a reviewed,
        # provider-specific Python dispatcher; the final venv interpreter is
        # recorded separately and rebased after the atomic payload move.
        executable = payload / "wuyong-provider-entry.py"
        executable.write_text(
            "#!/usr/bin/env python3\n"
            "from importlib.metadata import distribution\n"
            "import sys\n"
            f"DISTRIBUTION = {distribution!r}\n"
            f"EXPECTED_VERSION = {spec.version!r}\n"
            f"ENTRYPOINT = {executable_name!r}\n"
            "def main():\n"
            "    installed = distribution(DISTRIBUTION)\n"
            "    if installed.version != EXPECTED_VERSION:\n"
            "        raise SystemExit('managed Provider version mismatch')\n"
            "    matches = [ep for ep in installed.entry_points if ep.group == 'console_scripts' and ep.name == ENTRYPOINT]\n"
            "    if len(matches) != 1:\n"
            "        raise SystemExit('managed Provider entry point mismatch')\n"
            "    result = matches[0].load()()\n"
            "    return int(result) if isinstance(result, int) else 0\n"
            "if __name__ == '__main__':\n"
            "    raise SystemExit(main())\n",
            encoding="utf-8",
        )
        return executable, environment_python, {
            "archive_files": files,
            "archive_bytes": total,
            "environment_python": str(environment_python),
            "generated_console_entry": str(generated_console),
            "dependency_lock_sha256": _file_sha256(uv_lock),
            "installer_cache_policy": "transaction-private",
            "payload_identity": _tree_identity(payload),
        }
    if spec.provider_id == "archify":
        _validate_archify_worktree(package_root, spec)
        if (package_root / "archify" / "package.json").is_file():
            package_root = package_root / "archify"
        package = _load_json(package_root / "package.json", "Archify package metadata")
        bin_value = package.get("bin")
        bin_entry = bin_value.get("archify") if isinstance(bin_value, dict) else bin_value
        if package.get("name") != "archify" or str(package.get("version")) != spec.version or str(bin_entry).removeprefix("./") != "bin/archify.mjs":
            raise ProviderError("archify: package identity mismatch")
        _safe_copy_tree(package_root, payload)
        executable = payload / "bin" / "archify.mjs"
        return executable, node, {"archive_files": files, "archive_bytes": total}
    if spec.provider_id == "codegraph":
        npm_name = "npm.cmd" if os.name == "nt" else "npm"
        npm_value = shutil.which(npm_name) or shutil.which("npm")
        if not npm_value:
            raise ProviderError("npm is required to install CodeGraph")
        npm = Path(npm_value).resolve(strict=True)
        install_environment, install_paths = _private_install_environment(work_root)
        _safe_copy_tree(package_root, payload)
        lock_relative = Path(str((spec.lock.get("dependency_lock") or {}).get("repository_path") or ""))
        checked_lock = _assert_within(ROOT / lock_relative, ROOT, "CodeGraph dependency lock")
        if lock_relative.is_absolute() or not checked_lock.is_file() or _is_indirect(checked_lock):
            raise ProviderError("codegraph: checked-in package-lock.json is required")
        dependency = spec.lock.get("dependency_lock")
        if not isinstance(dependency, dict) or dependency.get("frozen_mode_required") is not True:
            raise ProviderError("codegraph: frozen dependency lock is not active")
        locked_sha = str(dependency.get("sha256") or "")
        if not locked_sha or _file_sha256(checked_lock) != locked_sha:
            raise ProviderError("codegraph: checked-in package-lock.json digest mismatch")
        manifest_relative = Path(str(dependency.get("package_manifest") or ""))
        checked_manifest = _assert_within(ROOT / manifest_relative, ROOT, "CodeGraph release package manifest")
        checked_manifest_sha256 = str(dependency.get("package_manifest_sha256") or "")
        if (
            manifest_relative.is_absolute()
            or not checked_manifest.is_file()
            or _is_indirect(checked_manifest)
            or not re.fullmatch(r"[0-9a-f]{64}", checked_manifest_sha256)
            or _file_sha256(checked_manifest) != checked_manifest_sha256
        ):
            raise ProviderError("codegraph: checked-in release package manifest identity mismatch")
        release_manifest = _load_json(checked_manifest, "CodeGraph release package manifest")
        executable_identity = spec.catalog.get("executable_identity")
        package_identity = spec.catalog.get("package_identity")
        expected_package = package_identity.get("name") if isinstance(package_identity, dict) else None
        expected_entry = executable_identity.get("relative_entry") if isinstance(executable_identity, dict) else None
        expected_bin = executable_identity.get("name") if isinstance(executable_identity, dict) else None
        if (
            release_manifest.get("name") != expected_package
            or str(release_manifest.get("version")) != spec.version
            or release_manifest.get("bin") != {expected_bin: expected_entry}
        ):
            raise ProviderError("codegraph: release package manifest differs from Catalog/Lock identity")
        shutil.copy2(checked_lock, payload / "package-lock.json")
        npm_argv: list[Path | str] = _npm_command(
            npm,
            install_paths["npm_cache"],
            "ci",
            "--ignore-scripts",
            "--no-bin-links",
            "--no-audit",
            "--no-fund",
            "--prefix",
            payload,
        )
        npm_environment = install_environment
        if offline_cache is not None:
            offline_npm_cache = offline_cache / "npm-cache"
            _safe_copy_tree(offline_npm_cache, install_paths["npm_cache"])
            npm_argv.append("--offline")
            npm_environment["npm_config_offline"] = "true"
        result = _run_bounded(
            npm_argv,
            cwd=payload,
            timeout=DEFAULT_TIMEOUT_SECONDS,
            env=npm_environment,
        )
        if result.returncode != 0 or result.timed_out:
            raise ProviderError(f"codegraph: local-prefix npm install failed: {result.stderr.strip()}")
        package = _load_json(payload / "package.json", "CodeGraph package metadata")
        if package.get("name") != expected_package or str(package.get("version")) != spec.version or package.get("bin") != {expected_bin: expected_entry}:
            raise ProviderError("codegraph: installed package identity mismatch")
        executable = payload / str(expected_entry or "")
        if not executable.is_file():
            raise ProviderError("codegraph: managed CLI entry is missing")
        npm_platform = {"win32": "win32", "linux": "linux", "darwin": "darwin"}.get(sys.platform)
        npm_architecture = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().casefold())
        if not npm_platform or not npm_architecture:
            raise ProviderError("codegraph: current npm platform package identity is unsupported")
        platform_package_name = f"@colbymchenry/codegraph-{npm_platform}-{npm_architecture}"
        platform_root = payload / "node_modules" / "@colbymchenry" / f"codegraph-{npm_platform}-{npm_architecture}"
        platform_manifest = _load_json(platform_root / "package.json", "CodeGraph platform package metadata")
        if platform_manifest.get("name") != platform_package_name or str(platform_manifest.get("version")) != spec.version:
            raise ProviderError("codegraph: installed platform package identity mismatch")
        lock_payload = _load_json(checked_lock, "CodeGraph package lock")
        locked_platform = (lock_payload.get("packages") or {}).get(f"node_modules/{platform_package_name}")
        platform_integrity = str(locked_platform.get("integrity") or "") if isinstance(locked_platform, dict) else ""
        if (
            not isinstance(locked_platform, dict)
            or str(locked_platform.get("version")) != spec.version
            or not re.fullmatch(r"sha512-[A-Za-z0-9+/]+={0,2}", platform_integrity)
        ):
            raise ProviderError("codegraph: current platform package is not fixed by package-lock.json")
        library_entry = platform_root / "lib" / "dist" / "index.js"
        if not library_entry.is_file():
            raise ProviderError("codegraph: managed library entry is missing")
        bundled_node = platform_root / ("node.exe" if os.name == "nt" else "node")
        bundled_launcher = platform_root / ("node.exe" if os.name == "nt" else "bin/codegraph")
        platform_cli_entry = platform_root / "lib" / "dist" / "bin" / "codegraph.js"
        platform_kernel = platform_root / "lib" / "kernel" / "codegraph-kernel.node"
        if not bundled_node.is_file() or _is_indirect(bundled_node):
            raise ProviderError("codegraph: managed platform Node runtime is missing or indirect")
        if not bundled_launcher.is_file() or _is_indirect(bundled_launcher):
            raise ProviderError("codegraph: managed platform launcher is missing or indirect")
        if not platform_cli_entry.is_file() or _is_indirect(platform_cli_entry):
            raise ProviderError("codegraph: managed platform CLI entry is missing or indirect")
        if not platform_kernel.is_file() or _is_indirect(platform_kernel):
            raise ProviderError("codegraph: managed platform kernel is missing or indirect")
        payload_identity = _tree_identity(payload)
        return executable, node, {
            "archive_files": files,
            "archive_bytes": total,
            "package_lock_sha256": _file_sha256(checked_lock),
            "installer_cache_policy": "transaction-private",
            "library_entry": library_entry.relative_to(payload).as_posix(),
            "library_entry_sha256": _file_sha256(library_entry),
            "library_interpreter": bundled_node.relative_to(payload).as_posix(),
            "library_interpreter_sha256": _file_sha256(bundled_node),
            "platform_package": platform_package_name,
            "platform_package_integrity": platform_integrity,
            "platform_package_manifest": (platform_root / "package.json").relative_to(payload).as_posix(),
            "platform_package_manifest_sha256": _file_sha256(platform_root / "package.json"),
            "platform_launcher": bundled_launcher.relative_to(payload).as_posix(),
            "platform_launcher_sha256": _file_sha256(bundled_launcher),
            "platform_cli_entry": platform_cli_entry.relative_to(payload).as_posix(),
            "platform_cli_entry_sha256": _file_sha256(platform_cli_entry),
            "platform_kernel": platform_kernel.relative_to(payload).as_posix(),
            "platform_kernel_sha256": _file_sha256(platform_kernel),
            "payload_identity": payload_identity,
        }
    raise ProviderError(f"{spec.provider_id}: artifact kind is not handled by its reviewed adapter")


def _stage_provider(
    spec: ProviderSpec,
    stage_root: Path,
    *,
    prepared_root: Path | None,
    offline_cache: Path | None,
    node: Path,
    fail_at: str,
) -> StagedProvider:
    if fail_at == f"stage:{spec.provider_id}":
        raise ProviderError(f"injected provider stage failure: {spec.provider_id}")
    work_root = stage_root / spec.stage_directory
    work_root.mkdir(parents=True, exist_ok=False)
    payload = work_root / "payload"
    if prepared_root is not None:
        executable, interpreter, detail = _prepared_provider(spec, prepared_root, payload)
    else:
        artifact = _obtain_artifact(spec, work_root, offline_cache)
        executable, interpreter, detail = _archive_provider(spec, artifact, work_root, payload, node, offline_cache)
    detail = dict(detail)
    detail["payload_identity"] = _provider_payload_identity(payload)
    receipt = {
        "schema_version": "wuyong-provider-stage-receipt/v1",
        "provider_id": spec.provider_id,
        "provider_version": spec.version,
        "provider_source_revision": spec.lock.get("git_commit") or spec.lock.get("artifact_sha256_or_registry_integrity"),
        "adapter_version": spec.adapter_version,
        "payload_root": str(payload),
        "executable": str(executable),
        "interpreter": str(interpreter) if interpreter else "",
        "detail": detail,
        "staged_at": _utc_now(),
        "status": "staged",
    }
    # The verification root is part of the initial durable stage inventory.
    # Provider processes may write only below this pre-created directory; no
    # new work-root child is learned after a verification command starts.
    verification_root = work_root / "verification-state"
    verification_root.mkdir(exist_ok=False)
    (verification_root / "provider-home").mkdir(exist_ok=False)
    (verification_root / "provider-temp").mkdir(exist_ok=False)
    (work_root / "provisional-receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return StagedProvider(spec, payload, executable, interpreter, receipt)


def _provider_argv(staged: StagedProvider, action: str) -> list[str]:
    prefix = [str(staged.interpreter), str(staged.executable)] if staged.interpreter else [str(staged.executable)]
    fixture = staged.payload_root / "provider-package.json"
    if fixture.is_file():
        return [*prefix, action, staged.spec.provider_id]
    if staged.spec.provider_id in {"graphify", "code-review-graph", "codegraph", "xerj", "moli"}:
        return [*prefix, "--version"] if action == "version" else [*prefix, "--help"]
    # Archify has no public --version flag.  Its exact version is
    # already verified from the locked package.json during staging; both
    # executable handshakes therefore use the public doctor command.
    return [*prefix, "doctor"]


def _verification_prefix(staged: StagedProvider) -> list[str]:
    return (
        [str(staged.interpreter), str(staged.executable)]
        if staged.interpreter
        else [str(staged.executable)]
    )


def _bounded_verification_diagnostic(value: str, maximum_bytes: int = 1024) -> str:
    encoded = value.encode("utf-8", errors="replace")
    if len(encoded) <= maximum_bytes:
        return value
    marker = b"...<bounded>..."
    allowance = maximum_bytes - len(marker)
    head = allowance // 2
    tail = allowance - head
    return (encoded[:head] + marker + encoded[-tail:]).decode("utf-8", errors="replace")


def _bounded_failure_diagnostic(error: BaseException) -> str:
    """Preserve both failures when diagnostic publication itself raises."""
    parts: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen and len(parts) < 8:
        seen.add(id(current))
        parts.append(_bounded_verification_diagnostic(str(current), 2048))
        current = current.__cause__ or current.__context__
    return _bounded_verification_diagnostic("; caused by: ".join(parts), 4096)


def _abandoned_verification_failure_payload(
    *,
    transaction_id: str,
    target_root: Path,
    provider_id: str,
    diagnostic: dict[str, Any],
    error: str,
) -> dict[str, Any]:
    return {
        "schema_version": "wuyong-provider-install-failure/v1",
        "installation_id": transaction_id,
        "status": "rolled-back",
        "target_root": str(target_root.resolve(strict=True)),
        "error": _bounded_verification_diagnostic(error, 2048),
        "legacy_provider_rollback": {"status": "not-started"},
        "rollback_problems": [],
        "failed_at": _utc_now(),
        "diagnostic_status": "abandoned-provider-verification",
        "manual_cleanup_required": True,
        "provider_id": provider_id,
        "diagnostic": dict(diagnostic),
    }


def _failure_receipt_raw(payload: dict[str, Any]) -> bytes:
    raw = (
        json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    if len(raw) > MAX_FAILURE_RECEIPT_BYTES:
        raise ProviderError("Provider failure receipt exceeds its fixed size limit")
    return raw


def _remove_unused_post_commit_verification(
    transaction_root: Path, marker: dict[str, Any],
) -> None:
    """Restore the existing abandoned-diagnostic layout from durable empty dirs."""

    root = transaction_root / "post-commit-verification"
    root_token = hashlib.sha256(str(root).encode("utf-8")).hexdigest()
    root_quarantine = _provider_cache.directory_deletion_quarantine_path(root, root_token)
    expected = marker.get("post_commit_cleanup_identity")
    if expected is None and not _lexists(root) and not _lexists(root_quarantine):
        return  # Older abandoned diagnostics never created this private tree.
    _validate_cleanup_manifest(expected, "unused post-commit verification")
    intent = marker.get("provider_verification_intent")
    claims = marker.get("provider_claims")
    if (
        not isinstance(intent, dict)
        or (marker.get("state"), intent.get("phase")) not in {
            ("providers-staged", "ready"), ("providers-staged", "running"),
            ("providers-staged", "process-closed"),
            ("abandoned-provider-verification", "abandoned-interrupted-output"),
        }
        or not isinstance(claims, list) or not claims
        or any(not isinstance(row, dict) for row in claims)
    ):
        raise ProviderError("unused post-commit verification has no stage-abandonment authority")
    provider_ids = [row.get("provider_id") for row in claims]
    if (
        any(not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", value) for value in provider_ids)
        or len(set(provider_ids)) != len(provider_ids)
        or intent.get("provider_id") not in provider_ids
    ):
        raise ProviderError("unused post-commit verification Provider claims are malformed")
    layout = {relative for provider_id in provider_ids for relative in (
        provider_id, f"{provider_id}/provider-home", f"{provider_id}/provider-temp",
    )}
    rows = expected["entries"]
    if (
        expected["total_bytes"] != 0
        or {row["path"] for row in rows} != layout
        or any(row["kind"] != "directory" for row in rows)
    ):
        raise ProviderError("unused post-commit verification manifest is not the fixed empty layout")
    # A prior exact removal can have consumed any registered empty directory.
    # Every remaining object, including a POSIX deletion quarantine, must still
    # have its original physical identity. Never learn a new cleanup manifest.
    if not _lexists(root):
        if not _lexists(root_quarantine):
            return
        observed = _tree_cleanup_identity(root_quarantine)
        if observed["root_identity"] != expected["root_identity"] or observed["entries"]:
            raise ProviderError("unused post-commit verification root quarantine changed; preserved")
    else:
        if _lexists(root_quarantine):
            raise ProviderError("unused post-commit verification has duplicate roots; preserved")
        observed = _tree_cleanup_identity(root)
        allowed = {row["path"]: row for row in rows}
        for row in rows:
            candidate = root / row["path"]
            token = hashlib.sha256(row["path"].encode("utf-8")).hexdigest()
            quarantine = _provider_cache.directory_deletion_quarantine_path(candidate, token)
            relative = quarantine.relative_to(root).as_posix()
            if _lexists(quarantine):
                if _lexists(candidate) or any(quarantine.iterdir()):
                    raise ProviderError("unused post-commit verification directory quarantine changed; preserved")
                allowed[relative] = {**row, "path": relative}
        if (
            observed["root_identity"] != expected["root_identity"]
            or any(row != allowed.get(row["path"]) for row in observed["entries"])
        ):
            raise ProviderError("unused post-commit verification changed before cleanup; preserved")
    _remove_tree_exact_manifest(root, expected, "unused post-commit verification")


def _ensure_abandoned_verification_failure_receipts(
    *,
    transaction_root: Path,
    managed_root: Path,
    target_root: Path,
    transaction_id: str,
    provider_id: str,
    diagnostic: dict[str, Any],
    error: str,
    marker: dict[str, Any],
    advance: Any,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Publish two immutable receipts before an abandoned lock is released."""

    _remove_unused_post_commit_verification(transaction_root, marker)
    local_path = transaction_root / "failure-receipt.json"
    managed_path = managed_root / f"provider-install-failure-{transaction_id}.json"
    contract = marker.get("abandoned_failure_receipt_contract")
    if contract is None:
        payload = _abandoned_verification_failure_payload(
            transaction_id=transaction_id,
            target_root=target_root,
            provider_id=provider_id,
            diagnostic=diagnostic,
            error=error,
        )
        raw = _failure_receipt_raw(payload)
        contract = {
            "schema_version": "wuyong-provider-abandoned-failure-receipt-contract/v1",
            "local_path": str(local_path),
            "managed_path": str(managed_path),
            "bytes": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            "payload": payload,
        }
        marker = advance({"abandoned_failure_receipt_contract": contract})
    if not isinstance(contract, dict):
        raise ProviderError("abandoned Provider failure receipt contract is malformed")
    payload = contract.get("payload")
    if not isinstance(payload, dict):
        raise ProviderError("abandoned Provider failure receipt payload is malformed")
    raw = _failure_receipt_raw(payload)
    raw_digest = hashlib.sha256(raw).hexdigest()
    if (
        contract.get("schema_version")
        != "wuyong-provider-abandoned-failure-receipt-contract/v1"
        or contract.get("local_path") != str(local_path)
        or contract.get("managed_path") != str(managed_path)
        or int(contract.get("bytes", -1)) != len(raw)
        or str(contract.get("sha256") or "") != raw_digest
        or payload.get("installation_id") != transaction_id
        or payload.get("provider_id") != provider_id
        or payload.get("target_root") != str(target_root.resolve(strict=True))
        or payload.get("status") != "rolled-back"
        or payload.get("diagnostic_status") != "abandoned-provider-verification"
        or payload.get("rollback_problems") != []
    ):
        raise ProviderError("abandoned Provider failure receipt contract changed")

    for path, identity_field in (
        (local_path, "failure_receipt_identity"),
        (managed_path, "managed_failure_receipt_identity"),
    ):
        expected = marker.get(identity_field)
        if expected is None:
            if _lexists(path):
                raise ProviderError(
                    f"abandoned Provider failure receipt appeared before identity registration: {path}"
                )
            observed = _write_json_atomic_new(path, payload)
            marker = advance({identity_field: observed})
            expected = observed
        if (
            not isinstance(expected, dict)
            or _is_indirect(path)
            or not path.is_file()
            or path.stat().st_size != len(raw)
            or _file_sha256(path) != raw_digest
            or _provider_cache.regular_file_cleanup_identity(path) != expected
        ):
            raise ProviderError(
                f"abandoned Provider failure receipt identity changed: {path}"
            )
    if local_path.read_bytes() != managed_path.read_bytes():
        raise ProviderError("abandoned Provider failure receipts disagree")
    return marker, payload


def _validate_abandoned_verification_failure_receipts(
    transaction_root: Path,
    managed_root: Path,
    marker: dict[str, Any],
) -> dict[str, Any]:
    transaction_id = str(marker.get("transaction_id") or "")
    local_path = transaction_root / "failure-receipt.json"
    managed_path = managed_root / f"provider-install-failure-{transaction_id}.json"
    local_identity = marker.get("failure_receipt_identity")
    managed_identity = marker.get("managed_failure_receipt_identity")
    if (
        not isinstance(local_identity, dict)
        or _is_indirect(local_path)
        or not local_path.is_file()
        or _provider_cache.regular_file_cleanup_identity(local_path) != local_identity
        or _is_indirect(managed_path)
        or not managed_path.is_file()
    ):
        raise ProviderError("abandoned Provider failure receipt identity is incomplete")
    local_raw = local_path.read_bytes()
    managed_raw = managed_path.read_bytes()
    if not local_raw or len(local_raw) > MAX_FAILURE_RECEIPT_BYTES or local_raw != managed_raw:
        raise ProviderError("abandoned Provider failure receipt bytes changed")
    intent = marker.get("provider_verification_intent")
    compatibility_mode = intent.get("compatibility_mode") if isinstance(intent, dict) else None
    if compatibility_mode != "pre-verification-output-intent/v1":
        if (
            not isinstance(managed_identity, dict)
            or _provider_cache.regular_file_cleanup_identity(managed_path)
            != managed_identity
        ):
            raise ProviderError("durable abandoned Provider failure receipt identity changed")
        contract = marker.get("abandoned_failure_receipt_contract")
        if not isinstance(contract, dict):
            raise ProviderError("abandoned Provider failure receipt contract is missing")
        payload = contract.get("payload")
        if (
            not isinstance(payload, dict)
            or _failure_receipt_raw(payload) != local_raw
            or int(contract.get("bytes", -1)) != len(local_raw)
            or str(contract.get("sha256") or "")
            != hashlib.sha256(local_raw).hexdigest()
        ):
            raise ProviderError("abandoned Provider failure receipt contract is inconsistent")
    try:
        failure = json.loads(local_raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ProviderError("abandoned Provider failure receipt is malformed") from exc
    if (
        not isinstance(failure, dict)
        or failure.get("schema_version") != "wuyong-provider-install-failure/v1"
        or failure.get("installation_id") != transaction_id
        or failure.get("status") != "rolled-back"
        or failure.get("target_root") != str(managed_root.parent.resolve(strict=True))
        or failure.get("rollback_problems") != []
    ):
        raise ProviderError("abandoned Provider failure receipt semantics changed")
    return failure


def _run_verification_command(
    staged: StagedProvider,
    *,
    action: str,
    argv: list[str],
    cwd: Path,
    environment: dict[str, str],
    results: list[dict[str, Any]],
    prepared_fixture: bool,
    directory_guard: _ProviderVerificationDirectoryGuard | None = None,
    process_started: Any | None = None,
    process_closed: Any | None = None,
) -> CommandResult:
    if directory_guard is not None:
        directory_guard.assert_current()
    result = _run_bounded(
        argv,
        cwd=cwd,
        env=environment,
        timeout=DEFAULT_TIMEOUT_SECONDS,
        process_started=process_started,
        process_closed=process_closed,
    )
    if directory_guard is not None:
        directory_guard.assert_current()
    results.append(
        {
            "action": action,
            "exit_code": result.returncode,
            "timed_out": result.timed_out,
            "truncated": result.truncated,
            "background_processes_started": result.background_processes_started,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
    )
    if result.returncode != 0 or result.timed_out or result.truncated or result.background_processes_started:
        stdout = _bounded_verification_diagnostic(result.stdout)
        stderr = _bounded_verification_diagnostic(result.stderr)
        raise _ProviderVerificationCommandFailure(
            f"{staged.spec.provider_id}: {action} verification failed: "
            f"exit_code={result.returncode}; timed_out={result.timed_out}; "
            f"truncated={result.truncated}; "
            f"background_processes_started={result.background_processes_started}; "
            f"stderr={stderr!r}; stdout={stdout!r}",
            result,
        )
    if prepared_fixture:
        try:
            observed = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise _ProviderVerificationCommandFailure(
                f"{staged.spec.provider_id}: fixture verification output is malformed",
                result,
            ) from exc
        if observed != {"provider": staged.spec.provider_id, "action": action, "status": "ok"}:
            raise _ProviderVerificationCommandFailure(
                f"{staged.spec.provider_id}: fixture verification identity mismatch",
                result,
            )
    return result


def _parse_bounded_json_file(path: Path, root: Path, label: str) -> Any:
    checked = _assert_within(path, root, label)
    if not checked.is_file() or _is_indirect(checked):
        raise ProviderError(f"{label} is missing or indirect")
    if checked.stat().st_size > MAX_OUTPUT_BYTES:
        raise ProviderError(f"{label} exceeds the bounded output limit")
    try:
        return json.loads(checked.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ProviderError(f"{label} is not valid bounded JSON") from exc


def _verify_capability_fixture(
    staged: StagedProvider,
    *,
    fixture_root: Path,
    environment: dict[str, str],
    results: list[dict[str, Any]],
    prepared_fixture: bool,
    directory_guard: _ProviderVerificationDirectoryGuard | None = None,
    process_started: Any | None = None,
    process_closed: Any | None = None,
) -> dict[str, Any]:
    """Exercise one fixed, offline capability fixture on the staged runtime."""
    if fixture_root.exists():
        raise ProviderError(f"{staged.spec.provider_id}: verification fixture root already exists")
    fixture_root.mkdir(parents=True)
    workspace = fixture_root / "workspace"
    state_root = fixture_root / "state"
    artifacts = fixture_root / "artifacts"
    workspace.mkdir()
    state_root.mkdir()
    artifacts.mkdir()
    (workspace / "service.py").write_text(
        "from helper import normalize\n\ndef execute(value):\n    return normalize(value)\n",
        encoding="utf-8",
    )
    (workspace / "helper.py").write_text(
        "def normalize(value):\n    return value.strip().lower()\n",
        encoding="utf-8",
    )
    prefix = _verification_prefix(staged)

    def invoke(action: str, native: list[str]) -> CommandResult:
        argv = _provider_argv(staged, action) if prepared_fixture else native
        return _run_verification_command(
            staged,
            action=action,
            argv=argv,
            cwd=workspace,
            environment=environment,
            results=results,
            prepared_fixture=prepared_fixture,
            directory_guard=directory_guard,
            process_started=process_started,
            process_closed=process_closed,
        )

    if staged.spec.provider_id == "moli":
        source = workspace / "browser-fixture.html"
        source.write_text(
            '<!doctype html><title>Moli install fixture</title><p id="ready">pending</p>'
            '<script>document.getElementById("ready").textContent="moli-js-ready"</script>',
            encoding="utf-8",
        )
        result = invoke("fixture-js-fetch", [*prefix, "fetch", "--dump", "markdown", "--wait-until", "done", "data:text/html," + urllib.parse.quote(source.read_text(encoding="utf-8"), safe="")])
        if not prepared_fixture and "moli-js-ready" not in result.stdout:
            raise ProviderError("moli: browser fixture did not execute JavaScript")
        return {"capabilities": ["browser-fetch"], "javascript_execution_verified": not prepared_fixture,
                "prepared_fixture": prepared_fixture, "persistent_service": False}

    if staged.spec.provider_id == "xerj":
        result = invoke("fixture-autoindex-cli-contract", [*prefix, "autoindex", "--help", "--disable-feedback"])
        required_flags = ("--no-semantic", "--no-graph", "--state-dir", "--dry-run", "--json")
        if not prepared_fixture and any(flag not in result.stdout for flag in required_flags):
            raise ProviderError("xerj: native autoindex CLI contract is incomplete")
        return {
            "capabilities": ["native-autoindex-cli-contract"],
            "prepared_fixture": prepared_fixture,
            "search_execution_verified": False,
            "search_requires_owned_loopback_node": True,
        }

    if staged.spec.provider_id == "graphify":
        invoke(
            "fixture-code-only-extraction",
            [*prefix, "extract", str(workspace), "--code-only", "--out", str(state_root)],
        )
        if prepared_fixture:
            return {"capabilities": ["code-only-extraction"], "prepared_fixture": True}
        graph = _parse_bounded_json_file(
            state_root / "graphify-out" / "graph.json",
            state_root,
            "Graphify fixture graph",
        )
        if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list) or not graph["nodes"]:
            raise ProviderError("graphify: code-only fixture produced no graph nodes")
        if not isinstance(graph.get("edges", graph.get("links", [])), list):
            raise ProviderError("graphify: code-only fixture graph edges are malformed")
        _tree_identity(state_root)
        return {"capabilities": ["code-only-extraction"], "graph_nodes": len(graph["nodes"])}

    if staged.spec.provider_id == "code-review-graph":
        # CRG rejects a directory that has no recognized project marker.  An
        # empty provider-owned marker avoids creating a Git repository (and a
        # branch) while keeping all generated graph state outside the source
        # workspace through the explicit --data-dir option.
        (workspace / ".code-review-graph").mkdir()
        before = _tree_identity(workspace)
        before_directories = sorted(
            path.relative_to(workspace).as_posix()
            for path in workspace.rglob("*")
            if path.is_dir()
        )
        crg_home = state_root / "crg-home"
        crg_data = state_root / "crg-data"
        crg_home.mkdir()
        crg_data.mkdir()
        environment.update({"CRG_DATA_DIR": str(state_root), "CRG_HOME": str(crg_home)})
        invoke(
            "fixture-graph-build-readonly",
            [
                *prefix,
                "build",
                "--repo",
                str(workspace),
                "--data-dir",
                str(crg_data),
                "--skip-flows",
                "--skip-postprocess",
            ],
        )
        after = _tree_identity(workspace)
        after_directories = sorted(
            path.relative_to(workspace).as_posix()
            for path in workspace.rglob("*")
            if path.is_dir()
        )
        if before != after or before_directories != after_directories:
            raise ProviderError("code-review-graph: graph-build fixture modified the source workspace")
        if not prepared_fixture and _tree_identity(state_root)["file_count"] < 1:
            raise ProviderError("code-review-graph: graph-build fixture produced no managed state")
        return {"capabilities": ["graph-build"], "workspace_readonly": True}

    if staged.spec.provider_id == "codegraph":
        # Use the provider's primary JavaScript grammar for the installation
        # handshake.  Python coverage remains exercised by the adapter E2E,
        # while this fixed pair verifies cross-file symbol extraction and an
        # exact query without depending on optional grammar behavior.
        (workspace / "service.js").write_text(
            "const { normalize } = require('./helper');\n"
            "function execute(value) { return normalize(value); }\n"
            "module.exports = { execute };\n",
            encoding="utf-8",
        )
        (workspace / "helper.js").write_text(
            "function normalize(value) { return value.trim().toLowerCase(); }\n"
            "module.exports = { normalize };\n",
            encoding="utf-8",
        )
        environment.update(
            {
                "CODEGRAPH_DIR": ".codegraph-wuyong",
                "CODEGRAPH_INSTALL_DIR": str(state_root / "managed-sdk-fallback"),
                "CODEGRAPH_NO_DAEMON": "1",
                "CODEGRAPH_NO_WATCH": "1",
                "CODEGRAPH_NO_PROMPT_HOOK": "1",
                "CODEGRAPH_NO_DOWNLOAD": "1",
                "CODEGRAPH_TELEMETRY": "0",
                "DO_NOT_TRACK": "1",
                "CODEGRAPH_BROWSER": "none",
            }
        )
        index_argv = [*prefix, "index", str(workspace)]
        if not prepared_fixture:
            detail = staged.receipt.get("detail")
            if not isinstance(detail, dict):
                raise ProviderError("codegraph: staged SDK identity detail is missing")
            library_relative = str(detail.get("library_entry") or "")
            interpreter_relative = str(detail.get("library_interpreter") or "")
            if not library_relative or not interpreter_relative:
                raise ProviderError("codegraph: staged bundled SDK identity is incomplete")
            library_entry = _assert_within(
                staged.payload_root / library_relative,
                staged.payload_root,
                "CodeGraph staged library entry",
            )
            library_interpreter = _assert_within(
                staged.payload_root / interpreter_relative,
                staged.payload_root,
                "CodeGraph staged bundled Node",
            )
            for label, path, expected in (
                ("library entry", library_entry, str(detail.get("library_entry_sha256") or "")),
                (
                    "bundled Node",
                    library_interpreter,
                    str(detail.get("library_interpreter_sha256") or ""),
                ),
            ):
                if (
                    not path.is_file()
                    or _is_indirect(path)
                    or not re.fullmatch(r"[0-9a-f]{64}", expected)
                    or _file_sha256(path) != expected
                ):
                    raise ProviderError(f"codegraph: staged {label} identity mismatch")
            bridge = _assert_within(
                CODEGRAPH_INDEX_BRIDGE,
                ROOT,
                "CodeGraph index bridge",
            )
            if not bridge.is_file() or _is_indirect(bridge):
                raise ProviderError("codegraph: canonical index bridge is unavailable")
            index_argv = [
                str(library_interpreter),
                str(bridge),
                str(library_entry),
                str(workspace),
                "--fixture-query",
                "execute",
            ]
        index_query = invoke("fixture-index-query", index_argv)
        if prepared_fixture:
            return {"capabilities": ["index", "query"], "prepared_fixture": True}
        index_root = workspace / ".codegraph-wuyong"
        if not index_root.is_dir() or _is_indirect(index_root) or _tree_identity(index_root)["file_count"] < 1:
            raise ProviderError("codegraph: index fixture produced no managed project index")
        try:
            query_payload = json.loads(index_query.stdout)
        except json.JSONDecodeError as exc:
            raise ProviderError("codegraph: query fixture did not return JSON") from exc
        if not isinstance(query_payload, (dict, list)) or "execute" not in json.dumps(query_payload).casefold():
            raise ProviderError(
                "codegraph: query fixture did not find the indexed symbol; "
                f"stdout={_bounded_verification_diagnostic(index_query.stdout)!r}; "
                f"stderr={_bounded_verification_diagnostic(index_query.stderr)!r}"
            )
        return {"capabilities": ["index", "query"], "query_symbol": "execute"}

    if staged.spec.provider_id == "archify":
        diagram_source = _assert_within(
            ROOT / "3rd-project" / "archify" / "archify" / "examples" / "web-app.architecture.json",
            ROOT,
            "Archify fixture source",
        )
        if not diagram_source.is_file() or _is_indirect(diagram_source):
            raise ProviderError("archify: fixed architecture fixture is unavailable")
        diagram_input = workspace / "input.json"
        shutil.copy2(diagram_source, diagram_input)
        validate = invoke(
            "fixture-validate",
            [*prefix, "validate", "architecture", str(diagram_input), "--json"],
        )
        output = artifacts / "architecture.html"
        deliver = invoke(
            "fixture-deliver",
            [*prefix, "deliver", "architecture", str(diagram_input), str(output), "--json"],
        )
        if prepared_fixture:
            return {"capabilities": ["validate", "deliver"], "prepared_fixture": True}
        for label, command_result in (("validate", validate), ("deliver", deliver)):
            try:
                command_payload = json.loads(command_result.stdout)
            except json.JSONDecodeError as exc:
                raise ProviderError(f"archify: {label} fixture did not return JSON") from exc
            if not isinstance(command_payload, dict):
                raise ProviderError(f"archify: {label} fixture JSON is not an object")
        if not output.is_file() or _is_indirect(output) or output.stat().st_size < 1 or output.stat().st_size > MAX_OUTPUT_BYTES:
            raise ProviderError("archify: deliver fixture did not produce a bounded direct HTML artifact")
        return {"capabilities": ["validate", "deliver"], "delivered_bytes": output.stat().st_size}

    raise ProviderError(f"unsupported required Provider fixture: {staged.spec.provider_id}")


def _verify_provider(
    staged: StagedProvider,
    *,
    fail_at: str,
    capability_fixture: bool = True,
    state_root: Path | None = None,
    publish_provisional: bool = True,
    directory_guard: _ProviderVerificationDirectoryGuard | None = None,
    process_started: Any | None = None,
    process_closed: Any | None = None,
) -> dict[str, Any]:
    if fail_at == f"verify:{staged.spec.provider_id}":
        raise ProviderError(f"injected provider verification failure: {staged.spec.provider_id}")
    results: list[dict[str, Any]] = []
    environment = dict(os.environ)
    verification_root = state_root or (staged.payload_root.parent / "verification-state")
    if directory_guard is None:
        verification_root.mkdir(parents=True, exist_ok=True)
    provider_home = verification_root / "provider-home"
    provider_temp = verification_root / "provider-temp"
    if directory_guard is None:
        provider_home.mkdir(exist_ok=True)
        provider_temp.mkdir(exist_ok=True)
    elif not provider_home.is_dir() or not provider_temp.is_dir():
        raise ProviderError("Provider verification private directories are unavailable")
    if directory_guard is not None:
        directory_guard.assert_current()
    environment.update({
        "ARCHIFY_UPDATE_CHECK_DISABLED": "1",
        "NO_UPDATE_NOTIFIER": "1",
        "npm_config_update_notifier": "false",
        "WUYONG_PROVIDER_NETWORK_POLICY": "offline-parameter-and-audited-environment",
        "WUYONG_PROVIDER_BACKGROUND_POLICY": "forbidden",
        "CODEGRAPH_NO_DOWNLOAD": "1",
        "HOME": str(provider_home),
        "USERPROFILE": str(provider_home),
        "TEMP": str(provider_temp),
        "TMP": str(provider_temp),
        "TMPDIR": str(provider_temp),
        "npm_config_offline": "true",
        "PYTHONDONTWRITEBYTECODE": "1",
        "XERJ_DISABLE_FEEDBACK": "true",
    })
    if staged.spec.provider_id == "codegraph":
        # CodeGraph enables Node's optional compile cache itself.  Keep that
        # cache out of the bounded verification output, including workers.
        environment["NODE_DISABLE_COMPILE_CACHE"] = "1"
    prepared_fixture = (staged.payload_root / "provider-package.json").is_file()
    for action in ("version", "smoke"):
        result = _run_verification_command(
            staged,
            action=action,
            argv=_provider_argv(staged, action),
            cwd=staged.payload_root,
            environment=environment,
            results=results,
            prepared_fixture=prepared_fixture,
            directory_guard=directory_guard,
            process_started=process_started,
            process_closed=process_closed,
        )
        if not prepared_fixture and action == "version" and staged.spec.provider_id != "archify" and staged.spec.version not in result.stdout + result.stderr:
            raise ProviderError(f"{staged.spec.provider_id}: version handshake did not report the active lock")
    fixture_checks: dict[str, Any] | None = None
    if capability_fixture:
        if fail_at == f"verify-fixture:{staged.spec.provider_id}":
            raise ProviderError(f"injected Provider capability fixture failure: {staged.spec.provider_id}")
        fixture_checks = _verify_capability_fixture(
            staged,
            fixture_root=verification_root / "capability-fixture",
            environment=environment,
            results=results,
            prepared_fixture=prepared_fixture,
            directory_guard=directory_guard,
            process_started=process_started,
            process_closed=process_closed,
        )
    detail = staged.receipt.get("detail")
    if isinstance(detail, dict):
        detail["payload_identity"] = _provider_payload_identity(staged.payload_root)
    staged.receipt.update({
        "verification": results,
        "capability_fixture": fixture_checks,
        "network_enforcement_level": "provider-arguments-and-audited-environment-only",
        "background_processes_started": any(
            bool(item["background_processes_started"]) for item in results
        ),
        "background_enforcement_level": "contained-process-tree-and-post-exit-observation",
        "status": "verified",
    })
    provisional_receipt = staged.payload_root.parent / "provisional-receipt.json"
    if (
        publish_provisional
        and capability_fixture
        and provisional_receipt.is_file()
        and not _is_indirect(provisional_receipt)
    ):
        provisional_receipt.write_text(
            json.dumps(staged.receipt, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return staged.receipt


def _cleanup_manifest_entry(
    manifest: dict[str, Any],
    relative_path: str,
    expected_kind: str,
) -> dict[str, Any]:
    entries = manifest.get("entries")
    if (
        not isinstance(entries, list)
        or len(entries) != int(manifest.get("entry_count", -1))
        or _canonical_digest(entries) != manifest.get("manifest_digest")
    ):
        raise ProviderError("Provider verification baseline cleanup identity is malformed")
    matches = [
        row
        for row in entries
        if isinstance(row, dict)
        and row.get("path") == relative_path
        and row.get("kind") == expected_kind
    ]
    if len(matches) != 1:
        raise ProviderError(
            f"Provider verification baseline lacks exactly one {expected_kind}: {relative_path}"
        )
    return dict(matches[0])


def _provider_verification_direct_children(manifest: dict[str, Any]) -> list[str]:
    entries = manifest.get("entries")
    if not isinstance(entries, list):
        raise ProviderError("Provider verification baseline has no entry list")
    names = {
        Path(str(row.get("path") or "")).parts[0]
        for row in entries
        if isinstance(row, dict) and Path(str(row.get("path") or "")).parts
    }
    if not names or any(Path(name).name != name for name in names):
        raise ProviderError("Provider verification baseline direct-child set is malformed")
    return sorted(names)


def _validated_provider_verification_stage(
    work_root: Path,
    baseline: dict[str, Any],
    *,
    direct_children: list[str],
    output_policy: dict[str, Any],
    expected_provisional: dict[str, Any] | None,
    allow_baseline_provisional: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate only the pre-registered verification output transition."""

    if _is_indirect(work_root) or not work_root.is_dir():
        raise ProviderError("Provider verification work root is missing or indirect")
    if sorted(child.name for child in work_root.iterdir()) != direct_children:
        raise ProviderError("Provider verification changed the registered direct-child set")
    observed = _tree_cleanup_identity(work_root)
    if observed.get("root_identity") != baseline.get("root_identity"):
        raise ProviderError("Provider verification work root identity changed")

    stable_before = _cleanup_identity_without_subtree(
        _cleanup_identity_without_subtree(baseline, "provisional-receipt.json"),
        "verification-state",
    )
    stable_after = _cleanup_identity_without_subtree(
        _cleanup_identity_without_subtree(observed, "provisional-receipt.json"),
        "verification-state",
    )
    if stable_after != stable_before:
        raise ProviderError("Provider verification changed a pre-existing staging object")

    verification_row = _cleanup_manifest_entry(baseline, "verification-state", "directory")
    verification_root = work_root / "verification-state"
    expected_policy = {
        "root": str(verification_root),
        "root_identity": [
            int(verification_row.get("device", -1)),
            int(verification_row.get("inode", -1)),
        ],
        "max_entries": MAX_VERIFICATION_ENTRIES,
        "max_files": MAX_VERIFICATION_FILES,
        "max_directories": MAX_VERIFICATION_DIRECTORIES,
        "max_total_bytes": MAX_OUTPUT_BYTES,
        "max_depth": MAX_VERIFICATION_DEPTH,
        "max_relative_path": MAX_VERIFICATION_RELATIVE_PATH,
        "max_absolute_path": WINDOWS_PROVIDER_PATH_BUDGET,
        "indirect_paths": "forbidden",
        "special_files": "forbidden",
    }
    if output_policy != expected_policy:
        raise ProviderError("Provider verification output policy changed")
    verification_identity = _tree_cleanup_identity(verification_root)
    if verification_identity.get("root_identity") != expected_policy["root_identity"]:
        raise ProviderError("Provider verification output root identity changed")
    verification_entries = verification_identity.get("entries")
    verification_files = [row for row in verification_entries or [] if isinstance(row, dict) and row.get("kind") == "file"]
    verification_directories = [row for row in verification_entries or [] if isinstance(row, dict) and row.get("kind") == "directory"]
    if (
        not isinstance(verification_entries, list)
        or len(verification_entries) > MAX_VERIFICATION_ENTRIES
        or len(verification_files) > MAX_VERIFICATION_FILES
        or len(verification_directories) > MAX_VERIFICATION_DIRECTORIES
        or int(verification_identity.get("total_bytes", -1)) > MAX_OUTPUT_BYTES
        or any(
            len(Path(str(row.get("path") or "")).parts) > MAX_VERIFICATION_DEPTH
            or len(str(row.get("path") or "")) > MAX_VERIFICATION_RELATIVE_PATH
            or (
                os.name == "nt"
                and len(str(verification_root / str(row.get("path") or "")))
                > WINDOWS_PROVIDER_PATH_BUDGET
            )
            for row in verification_entries
            if isinstance(row, dict)
        )
    ):
        raise ProviderError("Provider verification output exceeds its independent bounds")

    baseline_provisional = _cleanup_manifest_entry(
        baseline,
        "provisional-receipt.json",
        "file",
    )
    provisional = work_root / "provisional-receipt.json"
    if _is_indirect(provisional) or not provisional.is_file():
        raise ProviderError("Provider verification provisional receipt is missing or indirect")
    observed_provisional = _provider_cache.regular_file_cleanup_identity(provisional)
    allowed_provisional = []
    if allow_baseline_provisional:
        allowed_provisional.append(
            {key: baseline_provisional[key] for key in ("bytes", "sha256", "device", "inode")}
        )
    if expected_provisional is not None:
        allowed_provisional.append(
            {key: expected_provisional[key] for key in ("bytes", "sha256", "device", "inode")}
        )
    if observed_provisional not in allowed_provisional:
        raise ProviderError("Provider verification provisional receipt changed unexpectedly")
    return observed, verification_identity


def _validated_post_commit_verification(
    root: Path, baseline: dict[str, Any], provider_id: str,
) -> dict[str, Any]:
    """Accept bounded output only in the successful Provider's registered home/temp."""

    _validate_cleanup_manifest(baseline, "post-commit verification baseline")
    if Path(provider_id).name != provider_id or provider_id in {"", ".", ".."}:
        raise ProviderError("post-commit verification Provider ID is not canonical")
    observed = _tree_cleanup_identity(root)
    stable_before = baseline
    stable_after = observed
    for name in ("provider-home", "provider-temp"):
        relative = f"{provider_id}/{name}"
        expected_directory = _cleanup_manifest_entry(baseline, relative, "directory")
        if _cleanup_manifest_entry(observed, relative, "directory") != expected_directory:
            raise ProviderError("post-commit verification output directory identity changed")
        stable_before = _cleanup_identity_without_subtree(stable_before, relative)
        stable_after = _cleanup_identity_without_subtree(stable_after, relative)
    if stable_after != stable_before:
        raise ProviderError("post-commit verification changed an unregistered object")
    provider_root = root / provider_id
    prefix = provider_id + "/"
    rows = [
        {**row, "path": row["path"][len(prefix):]}
        for row in observed["entries"] if row["path"].startswith(prefix)
    ]
    if (
        len(rows) > MAX_VERIFICATION_ENTRIES
        or sum(row["kind"] == "file" for row in rows) > MAX_VERIFICATION_FILES
        or sum(row["kind"] == "directory" for row in rows) > MAX_VERIFICATION_DIRECTORIES
        or sum(row.get("bytes", 0) for row in rows) > MAX_OUTPUT_BYTES
        or any(
            len(Path(row["path"]).parts) > MAX_VERIFICATION_DEPTH
            or len(row["path"]) > MAX_VERIFICATION_RELATIVE_PATH
            or (os.name == "nt" and len(str(provider_root / row["path"])) > WINDOWS_PROVIDER_PATH_BUDGET)
            for row in rows
        )
    ):
        raise ProviderError("post-commit verification output exceeds its independent bounds")
    return observed


def _close_interrupted_provider_verification_process(intent: dict[str, Any]) -> dict[str, Any]:
    """Confirm that a durably recorded verification process can no longer write."""

    phase = str(intent.get("phase") or "")
    if phase == "ready":
        if intent.get("active_process") is not None:
            raise ProviderError("ready Provider verification intent unexpectedly has a process")
        return {"process_state": "not-started"}
    if phase == "abandoned-interrupted-output":
        return {"process_state": "previously-closed"}
    process_record = intent.get("active_process")
    if not isinstance(process_record, dict):
        raise ProviderError("interrupted Provider verification process record is missing")
    pid = process_record.get("pid")
    process_group = process_record.get("process_group")
    expected_start = process_record.get("process_start_identity")
    if (
        not isinstance(pid, int)
        or pid <= 0
        or not isinstance(process_group, int)
        or process_group <= 0
        or not isinstance(expected_start, str)
        or not expected_start
    ):
        raise ProviderError("interrupted Provider verification process identity is malformed")
    if phase == "process-closed":
        if process_record.get("tree_closed") is not True or intent.get("process_tree_closed") is not True:
            raise ProviderError("Provider verification process closure record is incomplete")
        return {"process_state": "durably-closed", "pid": pid}
    if phase != "running" or intent.get("process_tree_closed") is not False:
        raise ProviderError("interrupted Provider verification process phase is malformed")
    status, observed_start = _inspect_process_start_identity(pid)
    if status == "unavailable":
        raise ProviderError("interrupted Provider process identity cannot be inspected")
    if os.name == "nt":
        if status == "present" and observed_start == expected_start:
            # The containment Job Object is kill-on-close.  Seeing the exact
            # wrapper after its Manager owner exited means closure is not yet
            # proven, so keep the canonical lock rather than racing it.
            raise ProviderError("interrupted Windows Provider process is still present")
        return {"process_state": "confirmed-closed", "pid": pid}

    if process_group != pid:
        raise ProviderError("interrupted POSIX Provider process group identity changed")
    supervisor_pid = process_record.get("supervisor_pid")
    supervisor_start = process_record.get("supervisor_start_identity")
    if (
        not isinstance(supervisor_pid, int)
        or supervisor_pid <= 0
        or not isinstance(supervisor_start, str)
        or not supervisor_start
    ):
        raise ProviderError("interrupted POSIX Provider supervisor identity is malformed")
    supervisor_status, observed_supervisor_start = _inspect_process_start_identity(
        supervisor_pid
    )
    if supervisor_status == "unavailable":
        raise ProviderError("interrupted POSIX Provider supervisor cannot be inspected")
    supervisor_matches = (
        supervisor_status == "present"
        and observed_supervisor_start == supervisor_start
    )
    try:
        os.killpg(process_group, 0)
        group_present = True
    except ProcessLookupError:
        group_present = False
    except PermissionError as exc:
        raise ProviderError("interrupted POSIX Provider group cannot be inspected") from exc
    exact_group_identity = expected_start.startswith(
        ("linux-start-ticks:", "macos-start-time:")
    )
    if (
        group_present
        and exact_group_identity
        and status == "present"
        and observed_start == expected_start
    ):
        try:
            os.killpg(process_group, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if group_present:
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            status, observed_start = _inspect_process_start_identity(pid)
            supervisor_status, observed_supervisor_start = (
                _inspect_process_start_identity(supervisor_pid)
            )
            if supervisor_status == "unavailable":
                raise ProviderError(
                    "interrupted POSIX Provider supervisor cannot be inspected"
                )
            supervisor_matches = (
                supervisor_status == "present"
                and observed_supervisor_start == supervisor_start
            )
            try:
                os.killpg(process_group, 0)
                group_present = True
            except ProcessLookupError:
                group_present = False
            except PermissionError as exc:
                raise ProviderError("interrupted POSIX Provider group cannot be inspected") from exc
            if not group_present:
                break
            time.sleep(0.02)
        else:
            detail = (
                "matching supervisor remains active"
                if supervisor_matches
                else "supervisor identity is absent or changed"
            )
            raise ProviderError(
                "interrupted POSIX Provider process group did not close; " + detail
            )
    return {
        "process_state": "confirmed-closed",
        "pid": pid,
        "supervisor_pid": supervisor_pid,
    }


def _validate_interrupted_provider_verification_output(
    transaction_root: Path,
    marker: dict[str, Any],
) -> dict[str, Any]:
    """Validate a pre-registered verification sink without authorizing deletion."""

    intent = marker.get("provider_verification_intent")
    if (
        isinstance(intent, dict)
        and intent.get("compatibility_mode")
        == "pre-verification-output-intent/v1"
    ):
        remaining = intent.get("remaining_stage_cleanup_identity")
        stage_directory = str(intent.get("stage_directory") or "")
        stage_root = transaction_root / "s"
        work_root = stage_root / stage_directory
        raw_stage_identity = intent.get("stage_root_identity") or marker.get(
            "provider_stage_root_identity"
        )
        if (
            marker.get("state") != "abandoned-provider-verification"
            or intent.get("phase") != "abandoned-interrupted-output"
            or Path(stage_directory).name != stage_directory
            or Path(str(intent.get("work_root") or "")) != work_root
            or not isinstance(remaining, dict)
            or not isinstance(raw_stage_identity, list)
            or len(raw_stage_identity) != 2
            or _is_indirect(stage_root)
            or not stage_root.is_dir()
            or _path_identity(stage_root)
            != (int(raw_stage_identity[0]), int(raw_stage_identity[1]))
            or {child.name for child in stage_root.iterdir()} != {stage_directory}
            or _tree_cleanup_identity(work_root) != remaining
            or intent.get("deletion_authority") is not False
        ):
            raise ProviderError("migrated Provider verification diagnostic changed")
        return dict(intent.get("diagnostic") or {})
    claims = marker.get("provider_claims")
    if (
        marker.get("state") not in {"providers-staged", "abandoned-provider-verification"}
        or not isinstance(intent, dict)
        or intent.get("phase") not in {
            "ready",
            "running",
            "process-closed",
            "abandoned-interrupted-output",
        }
        or not isinstance(claims, list)
        or any(not isinstance(row, dict) for row in claims)
    ):
        raise ProviderError("interrupted Provider verification intent is malformed")
    provider_id = str(intent.get("provider_id") or "")
    stage_directory = str(intent.get("stage_directory") or "")
    if not provider_id or Path(stage_directory).name != stage_directory:
        raise ProviderError("interrupted Provider verification identity is malformed")
    claim_map = {str(row.get("provider_id") or ""): row for row in claims}
    if len(claim_map) != len(claims) or provider_id not in claim_map:
        raise ProviderError("interrupted Provider verification claim is missing or duplicated")
    stage_root = transaction_root / "s"
    expected_stage_names = {
        str(row.get("stage_directory") or "")
        for row in claims
    }
    if (
        any(Path(name).name != name for name in expected_stage_names)
        or _is_indirect(stage_root)
        or not stage_root.is_dir()
        or {child.name for child in stage_root.iterdir()} != expected_stage_names
    ):
        raise ProviderError("interrupted Provider verification stage set changed")
    active_claim = claim_map[provider_id]
    baseline = active_claim.get("stage_cleanup_identity")
    work_root = stage_root / stage_directory
    direct_children = intent.get("direct_children")
    output_policy = intent.get("verification_output_policy")
    if (
        Path(str(intent.get("work_root") or "")) != work_root
        or not isinstance(baseline, dict)
        or intent.get("baseline_manifest_digest") != baseline.get("manifest_digest")
        or not isinstance(direct_children, list)
        or any(not isinstance(name, str) for name in direct_children)
        or not isinstance(output_policy, dict)
    ):
        raise ProviderError("interrupted Provider verification baseline changed")
    observed, verification_identity = _validated_provider_verification_stage(
        work_root,
        baseline,
        direct_children=list(direct_children),
        output_policy=output_policy,
        expected_provisional=None,
        allow_baseline_provisional=True,
    )
    for other_id, row in claim_map.items():
        if other_id == provider_id:
            continue
        other_stage = stage_root / str(row.get("stage_directory") or "")
        other_identity = row.get("stage_cleanup_identity")
        if not isinstance(other_identity, dict) or _tree_cleanup_identity(other_stage) != other_identity:
            raise ProviderError(
                f"interrupted Provider verification changed another stage: {other_id}"
            )
    return {
        "provider_id": provider_id,
        "verification_entry_count": int(verification_identity.get("entry_count", -1)),
        "verification_total_bytes": int(verification_identity.get("total_bytes", -1)),
        "observed_stage_manifest_digest": str(observed.get("manifest_digest") or ""),
    }


def _parse_public_skills() -> list[dict[str, str]]:
    text = VERSION_REGISTRY.read_text(encoding="utf-8")
    match = re.search(r"```json\s*(\{.*?\})\s*```", text, re.DOTALL)
    if match is None:
        raise ProviderError("wuyong-skill-versions.md has no fenced JSON Registry")
    payload = json.loads(match.group(1))
    rows = payload.get("skills")
    if payload.get("registry_scope") != "public_installable_skills" or not isinstance(rows, list):
        raise ProviderError("public Skill Registry contract is invalid")
    result: list[dict[str, str]] = []
    names: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ProviderError("public Skill Registry contains an invalid row")
        name = str(row.get("name") or "")
        relative = str(row.get("path") or "")
        version = str(row.get("version") or "")
        if not name or name in names or name in {"wuyong-graphify", "wuyong-codegraph", "wuyong-code-review-graph", "wuyong-archify"}:
            raise ProviderError(f"public Skill Registry name is invalid: {name}")
        source = _assert_within(ROOT / relative, ROOT, "public Skill source")
        if not (source / "SKILL.md").is_file() or (source / "VERSION").read_text(encoding="utf-8").strip() != version:
            raise ProviderError(f"public Skill identity mismatch: {name}")
        names.add(name)
        result.append({"name": name, "path": relative, "version": version})
    if payload.get("installable_skill_count") != len(result) or payload.get("discoverable_skill_count") != len(result):
        raise ProviderError("public Skill Registry count mismatch")
    return result


def _copy_skill(source: Path, target: Path) -> None:
    ignored = shutil.ignore_patterns("__pycache__", ".pytest_cache", ".ruff_cache", "_artifacts", ".DS_Store")
    shutil.copytree(source, target, symlinks=False, ignore=ignored)
    marker = {
        "schema_version": "1.0",
        "repository": "dodomouse/aiskill",
        "skill_name": source.name,
        "install_kind": "copy-transaction",
        "source_path": str(source),
        "source_identity": _skill_payload_identity(source),
    }
    (target / ".aiskill-managed.json").write_text(json.dumps(marker, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


def _staged_skill_is_exact(source: Path, candidate: Path, kind: str) -> bool:
    if kind == "symlink-transaction":
        return candidate.is_symlink() and candidate.resolve(strict=True) == source.resolve(strict=True)
    if _is_indirect(candidate) or not candidate.is_dir():
        return False
    ignored = {"__pycache__", ".pytest_cache", ".ruff_cache", "_artifacts", ".DS_Store"}
    expected: dict[str, tuple[int, str]] = {}
    for path in sorted(source.rglob("*"), key=lambda item: item.as_posix()):
        relative = path.relative_to(source)
        if any(part in ignored for part in relative.parts):
            continue
        if _is_indirect(path):
            return False
        if path.is_file():
            digest, size = _file_sha256_size(path)
            expected[relative.as_posix()] = (size, digest)
        elif not path.is_dir():
            return False
    marker = candidate / ".aiskill-managed.json"
    if not marker.is_file() or _is_indirect(marker):
        return False
    marker_digest, marker_size = _file_sha256_size(marker)
    expected[".aiskill-managed.json"] = (marker_size, marker_digest)
    observed: dict[str, tuple[int, str]] = {}
    for path in sorted(candidate.rglob("*"), key=lambda item: item.as_posix()):
        if _is_indirect(path):
            return False
        if path.is_file():
            digest, size = _file_sha256_size(path)
            observed[path.relative_to(candidate).as_posix()] = (size, digest)
        elif not path.is_dir():
            return False
    return observed == expected


def _relative_target(path: Path, root: Path, label: str, *, allow_final_indirect: bool = False) -> str:
    lexical = Path(os.path.abspath(path))
    resolved_root = root.resolve(strict=True)
    if allow_final_indirect:
        _assert_plain_ancestry(lexical.parent, resolved_root, label)
        try:
            relative = lexical.relative_to(Path(os.path.abspath(root)))
        except ValueError as exc:
            raise ProviderError(f"{label} escapes its installation root") from exc
        if not relative.parts:
            raise ProviderError(f"{label} cannot be the installation root")
        return relative.as_posix()
    resolved = _assert_within(lexical, resolved_root, label)
    _assert_plain_ancestry(lexical, resolved_root, label)
    try:
        relative = resolved.relative_to(resolved_root)
    except ValueError as exc:  # pragma: no cover - guarded by _assert_within
        raise ProviderError(f"{label} escapes its installation root") from exc
    if not relative.parts:
        raise ProviderError(f"{label} cannot be the installation root")
    return relative.as_posix()


def _snapshot_target(root: Path, value: str, label: str) -> Path:
    relative = Path(value)
    if relative.is_absolute() or not relative.parts or any(part in {"", ".", ".."} for part in relative.parts):
        raise ProviderError(f"{label} is not a safe relative target: {value}")
    target = Path(os.path.abspath(root / relative))
    _assert_within(target, root, label)
    return target


def _generation_provider_ids(runtime: dict[str, Any]) -> tuple[str, ...]:
    rows = runtime.get("providers")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ProviderError("managed generation Provider inventory is malformed")
    ids = tuple(str(row.get("id") or "") for row in rows)
    if ids not in {PROVIDER_IDS, PREVIOUS_PROVIDER_IDS, LEGACY_PROVIDER_IDS}:
        raise ProviderError("managed generation does not contain a recognized complete Provider group")
    return ids


def _active_installation(target_root: Path, skills: list[dict[str, str]]) -> dict[str, Any] | None:
    managed_root = target_root / MANAGED_DIRECTORY
    runtime_path = managed_root / RUNTIME_MANIFEST
    receipt_path = managed_root / INSTALL_RECEIPT
    metadata_root = managed_root / "metadata"
    present = tuple(_lexists(path) for path in (runtime_path, receipt_path, metadata_root))
    if not any(present):
        return None
    if not all(present):
        raise ProviderError("existing managed installation is incomplete; refusing to snapshot it")
    for path, label, directory in (
        (runtime_path, "active runtime manifest", False),
        (receipt_path, "active install receipt", False),
        (metadata_root, "active identity metadata", True),
    ):
        if _is_indirect(path) or (not path.is_dir() if directory else not path.is_file()):
            raise ProviderError(f"{label} is missing, indirect or has the wrong type: {path}")
        _assert_plain_ancestry(path, target_root.resolve(strict=True), label)
    runtime = _load_json(runtime_path, "active Provider runtime")
    provider_ids = _generation_provider_ids(runtime)
    receipt = _load_json(receipt_path, "active Provider install receipt")
    installation_id = str(runtime.get("installation_id") or "")
    if (
        runtime.get("schema_version") != "wuyong-provider-runtime/v1"
        or receipt.get("schema_version") != "wuyong-provider-install-receipt/v1"
        or receipt.get("status") != "success"
        or not installation_id
        or receipt.get("installation_id") != installation_id
        or receipt.get("provider_group") != PROVIDER_GROUP
        or receipt.get("provider_install_order") != list(provider_ids)
        or receipt.get("skill_install_started_after_provider_commit") is not True
        or receipt.get("global_side_effects") != []
        or receipt.get("transaction_cleanup")
        != _expected_transaction_cleanup_receipt(managed_root, installation_id)
    ):
        raise ProviderError("existing managed runtime and install receipt are not identity-bound")
    rows = runtime.get("providers")
    if (
        not isinstance(rows, list)
        or [str(row.get("id") or "") for row in rows if isinstance(row, dict)] != list(provider_ids)
        or receipt.get("providers") != rows
    ):
        raise ProviderError("existing managed runtime does not contain the required Provider group")
    providers: list[dict[str, Any]] = []
    resolver = _load_provider_resolver()
    for provider_id in provider_ids:
        matches = [row for row in rows if isinstance(row, dict) and row.get("id") == provider_id]
        if len(matches) != 1:
            raise ProviderError(f"existing Provider runtime identity is ambiguous: {provider_id}")
        source = Path(str(matches[0].get("runtime_root") or ""))
        if not source.is_dir() or _is_indirect(source):
            raise ProviderError(f"existing Provider payload is missing or indirect: {provider_id}")
        relative = _relative_target(source, target_root, f"existing Provider {provider_id}")
        relative_parts = Path(relative).parts
        canonical = _is_canonical_provider_relative(tuple(relative_parts), provider_id)
        if not canonical:
            raise ProviderError(f"existing Provider runtime root is outside its canonical layout: {provider_id}")
        try:
            resolved_provider = resolver.validate_managed_generation(target_root, provider_id)
        except Exception as exc:
            raise ProviderError(f"existing Provider runtime identity is invalid: {provider_id}: {exc}") from exc
        if Path(str(resolved_provider.get("runtime_root") or "")).resolve(strict=True) != source.resolve(strict=True):
            raise ProviderError(f"existing Provider resolver target mismatch: {provider_id}")
        provider_receipt = _load_json(Path(resolved_provider["install_receipt"]), f"existing Provider receipt {provider_id}")
        detail = provider_receipt.get("detail")
        if not isinstance(detail, dict) or detail.get("payload_identity") != _provider_payload_identity(source):
            raise ProviderError(f"existing Provider payload identity mismatch: {provider_id}")
        providers.append({"id": provider_id, "source": source, "target_relative": relative})
    expected_skills = {row["name"]: row for row in skills}
    receipt_skills = receipt.get("skills")
    expected_skill_names = [row["name"] for row in skills]
    migration = _load_visible_skill_migration()
    retired_skill_names = set(getattr(migration, "RETIRED_VISIBLE_SKILLS", ())) - set(expected_skills)
    if (
        not expected_skills
        or len(expected_skills) != len(skills)
        or "wuyong-code-review" not in expected_skills
        or not isinstance(receipt_skills, list)
        or not all(isinstance(row, dict) for row in receipt_skills)
    ):
        raise ProviderError("existing install receipt does not bind the canonical public Skill set")
    receipt_names = [str(row.get("name") or "") for row in receipt_skills]
    if len(receipt_names) != len(set(receipt_names)):
        raise ProviderError("existing install receipt does not bind the canonical public Skill set")
    retained_receipt_skills = [row for row in receipt_skills if str(row.get("name") or "") not in retired_skill_names]
    retired_receipt_skills = [row for row in receipt_skills if str(row.get("name") or "") in retired_skill_names]
    if [str(row.get("name") or "") for row in retained_receipt_skills] != expected_skill_names:
        raise ProviderError("existing install receipt does not bind the canonical public Skill set")
    for expected, observed in zip(skills, retained_receipt_skills):
        if (
            not isinstance(observed, dict)
            or any(observed.get(key) != expected[key] for key in ("name", "path"))
            or not isinstance(observed.get("version"), str)
            or not observed["version"]
            or observed.get("install_kind") not in {
                "copy-transaction",
                "copy-fallback-transaction",
                "symlink-transaction",
            }
        ):
            raise ProviderError("existing install receipt Skill identity is malformed")
    for observed in retired_receipt_skills:
        observed_name = str(observed.get("name") or "")
        if (
            observed.get("path") != observed_name
            or not isinstance(observed.get("version"), str)
            or not observed["version"]
            or observed.get("install_kind") not in {
                "copy-transaction",
                "copy-fallback-transaction",
                "symlink-transaction",
            }
        ):
            raise ProviderError("existing install receipt Skill identity is malformed")
    cross = receipt.get("cross_verification")
    if not isinstance(cross, dict) or cross.get("status") != "pass":
        raise ProviderError("existing install receipt has no successful cross verification")
    skill_rows: list[dict[str, Any]] = []
    installed_skills = {row["name"]: row for row in retained_receipt_skills}
    for name in sorted(expected_skills):
        source = target_root / name
        installed = installed_skills[name]
        for filename in ("SKILL.md", "VERSION", "skill.capability.json"):
            if not (source / filename).is_file() or _is_indirect(source / filename):
                raise ProviderError(f"existing Skill identity is incomplete: {name}")
        if (source / "VERSION").read_text(encoding="utf-8").strip() != installed["version"]:
            raise ProviderError(f"existing Skill version differs from its install receipt: {name}")
        if source.is_symlink():
            if installed["install_kind"] != "symlink-transaction":
                raise ProviderError(f"existing Skill link kind differs from its install receipt: {name}")
            expected_source = (ROOT / expected_skills[name]["path"]).resolve(strict=True)
            if source.resolve(strict=True) != expected_source:
                raise ProviderError(f"existing Skill link is not repository-managed: {name}")
            skill_rows.append({"name": name, "source": source, "target_relative": name, "kind": "repository-symlink", "link_source": str(expected_source)})
        elif source.is_dir() and not _is_indirect(source):
            _assert_plain_ancestry(source, target_root.resolve(strict=True), f"existing Skill {name}")
            marker = source / ".aiskill-managed.json"
            if not marker.is_file() or _is_indirect(marker):
                raise ProviderError(f"existing copied Skill lacks its managed marker: {name}")
            marker_payload = _load_json(marker, f"existing copied Skill marker {name}")
            if installed["install_kind"] not in {"copy-transaction", "copy-fallback-transaction"} or marker_payload.get("repository") != "dodomouse/aiskill" or marker_payload.get("skill_name") != name:
                raise ProviderError(f"existing copied Skill marker identity mismatch: {name}")
            if marker_payload.get("source_identity") != _skill_payload_identity(source):
                raise ProviderError(f"existing copied Skill payload identity mismatch: {name}")
            skill_rows.append({"name": name, "source": source, "target_relative": name, "kind": "directory"})
        else:
            raise ProviderError(f"existing Skill is missing, indirect or unmanaged: {name}")
    return {
        "installation_id": installation_id,
        "runtime_path": runtime_path,
        "receipt_path": receipt_path,
        "metadata_root": metadata_root,
        "providers": providers,
        "skills": skill_rows,
    }


def _capture_installation_snapshot(
    target_root: Path,
    destination: Path,
    skills: list[dict[str, str]],
    *,
    active_installation_id: str,
    repository_contract_sources: tuple[Path, Path] | None = None,
) -> dict[str, Any] | None:
    active = _active_installation(target_root, skills)
    if active is None:
        return None
    destination.mkdir(parents=True, exist_ok=False)
    payload = destination / "payload"
    payload.mkdir()
    shutil.copy2(active["runtime_path"], payload / RUNTIME_MANIFEST)
    shutil.copy2(active["receipt_path"], payload / INSTALL_RECEIPT)
    metadata_target = payload / "metadata"
    _safe_copy_tree(active["metadata_root"], metadata_target)
    active_runtime = _load_json(active["runtime_path"], "active Provider runtime")
    repository_contract_root = payload / "repository-contracts"
    repository_contract_root.mkdir()
    repository_lock_target = repository_contract_root / LOCK_PATH.name
    repository_compatibility_target = repository_contract_root / COMPATIBILITY_PATH.name
    if repository_contract_sources is None:
        # Retain the already identity-bound installed generation's contracts.
        # A normal install may start after repository contracts have advanced,
        # including upgrades between two complete five-Provider generations.
        repository_contract_sources = (metadata_target / LOCK_PATH.name, metadata_target / COMPATIBILITY_PATH.name)
    lock_source, compatibility_source = repository_contract_sources or (LOCK_PATH, COMPATIBILITY_PATH)
    for source, target, digest_field in (
        (lock_source, repository_lock_target, "lock_digest"),
        (compatibility_source, repository_compatibility_target, "compatibility_digest"),
    ):
        if not source.is_file() or _is_indirect(source):
            raise ProviderError(f"active repository contract is missing or indirect: {source}")
        payload_value = _load_json(source, "active repository contract")
        if active_runtime.get(digest_field) != _canonical_digest(payload_value):
            raise ProviderError("active repository contracts do not bind the installation being snapshotted")
        shutil.copy2(source, target)
    provider_rows: list[dict[str, Any]] = []
    for row in active["providers"]:
        copied = payload / "providers" / row["id"]
        _safe_copy_tree(row["source"], copied)
        provider_rows.append({
            "id": row["id"],
            "target_relative": row["target_relative"],
            "snapshot_relative": copied.relative_to(destination).as_posix(),
            "identity": _tree_identity(copied),
            "cleanup_identity": _tree_cleanup_identity(copied),
        })
    skill_rows: list[dict[str, Any]] = []
    for row in active["skills"]:
        recorded = {key: row[key] for key in ("name", "target_relative", "kind")}
        if row["kind"] == "directory":
            copied = payload / "skills" / row["name"]
            _safe_copy_tree(row["source"], copied)
            recorded.update({
                "snapshot_relative": copied.relative_to(destination).as_posix(),
                "identity": _tree_identity(copied),
                "cleanup_identity": _tree_cleanup_identity(copied),
            })
        else:
            recorded["link_source"] = row["link_source"]
        skill_rows.append(recorded)
    runtime_file = payload / RUNTIME_MANIFEST
    receipt_file = payload / INSTALL_RECEIPT
    runtime_sha256, runtime_bytes = _file_sha256_size(runtime_file)
    receipt_sha256, receipt_bytes = _file_sha256_size(receipt_file)
    runtime_metadata = runtime_file.lstat()
    receipt_metadata = receipt_file.lstat()
    manifest = {
        "schema_version": "wuyong-provider-install-snapshot/v1",
        "snapshot_id": uuid.uuid4().hex,
        "target_root": str(target_root.resolve(strict=True)),
        "active_installation_id": active_installation_id,
        "previous_installation_id": active["installation_id"],
        "runtime_sha256": runtime_sha256,
        "runtime_bytes": runtime_bytes,
        "runtime_device": int(runtime_metadata.st_dev),
        "runtime_inode": int(runtime_metadata.st_ino),
        "receipt_sha256": receipt_sha256,
        "receipt_bytes": receipt_bytes,
        "receipt_device": int(receipt_metadata.st_dev),
        "receipt_inode": int(receipt_metadata.st_ino),
        "metadata_identity": _tree_identity(metadata_target),
        "metadata_cleanup_identity": _tree_cleanup_identity(metadata_target),
        "repository_lock_sha256": _file_sha256(repository_lock_target),
        "repository_compatibility_sha256": _file_sha256(repository_compatibility_target),
        "providers": provider_rows,
        "skills": skill_rows,
        "captured_at": _utc_now(),
    }
    (destination / SNAPSHOT_MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def _previous_snapshot_recovery_identity(
    snapshot_root: Path,
    target_root: Path,
    expected: dict[str, Any],
    skills: list[dict[str, str]],
) -> tuple[dict[str, Path], dict[str, Any]]:
    """Prove snapshot items consumed by atomic restoration to fixed targets.

    The original durable tree and manifest remain authoritative. A whole
    missing payload is accepted only while its exact filesystem object and
    contents exist at its registered target. No observed residual is adopted.
    """
    _validate_cleanup_manifest(expected, "previous snapshot cleanup")
    manifest_row = _cleanup_manifest_entry(expected, SNAPSHOT_MANIFEST, "file")
    manifest_path = snapshot_root / SNAPSHOT_MANIFEST
    if _provider_cache.regular_file_cleanup_identity(manifest_path) != {
        key: manifest_row[key] for key in ("bytes", "sha256", "device", "inode")
    }:
        raise ProviderError("previous snapshot manifest differs from its durable identity")
    manifest = _load_json(manifest_path, "previous snapshot recovery manifest")
    descriptors: list[tuple[str, Path, str, dict[str, Any]]] = []
    for filename, label in ((RUNTIME_MANIFEST, "runtime"), (INSTALL_RECEIPT, "receipt")):
        descriptors.append((
            "payload/" + filename, target_root / MANAGED_DIRECTORY / filename, "file",
            {key: manifest.get(label + "_" + key) for key in ("bytes", "sha256", "device", "inode")},
        ))
    descriptors.append((
        "payload/metadata", target_root / MANAGED_DIRECTORY / "metadata", "directory",
        manifest.get("metadata_cleanup_identity"),
    ))
    providers = manifest.get("providers")
    if (
        not isinstance(providers, list)
        or any(not isinstance(row, dict) for row in providers)
        or tuple(row.get("id") for row in providers) not in {PROVIDER_IDS, PREVIOUS_PROVIDER_IDS, LEGACY_PROVIDER_IDS}
    ):
        raise ProviderError("previous snapshot recovery Provider claims are malformed")
    for row in providers:
        provider_id = row["id"]
        relative = str(row.get("snapshot_relative") or "")
        target_relative = str(row.get("target_relative") or "")
        if (
            relative != "payload/providers/" + provider_id
            or not _is_canonical_provider_relative(tuple(Path(target_relative).parts), provider_id)
        ):
            raise ProviderError("previous snapshot recovery Provider claim is outside its fixed paths")
        descriptors.append((relative, _snapshot_target(target_root, target_relative, "snapshot recovery Provider"), "directory", row.get("cleanup_identity")))
    skill_rows = manifest.get("skills")
    names = {row["name"] for row in skills}
    if (
        not isinstance(skill_rows, list) or len(skill_rows) != len(names)
        or any(not isinstance(row, dict) for row in skill_rows)
        or {row.get("name") for row in skill_rows} != names
    ):
        raise ProviderError("previous snapshot recovery Skill claims are malformed")
    for row in skill_rows:
        name = row["name"]
        if Path(name).name != name or row.get("target_relative") != name:
            raise ProviderError("previous snapshot recovery Skill claim is outside its fixed target")
        if row.get("kind") == "directory":
            relative = str(row.get("snapshot_relative") or "")
            if relative != "payload/skills/" + name:
                raise ProviderError("previous snapshot recovery Skill source is outside its fixed path")
            descriptors.append((relative, target_root / name, "directory", row.get("cleanup_identity")))
        elif row.get("kind") != "repository-symlink":
            raise ProviderError("previous snapshot recovery Skill kind is invalid")

    sources: dict[str, Path] = {}
    residual = expected
    for relative, target, kind, claim in descriptors:
        root_row = _cleanup_manifest_entry(expected, relative, kind)
        if kind == "file":
            registered = {key: root_row[key] for key in ("bytes", "sha256", "device", "inode")}
        else:
            prefix = relative + "/"
            entries = [
                {**row, "path": row["path"][len(prefix):]}
                for row in expected["entries"] if row["path"].startswith(prefix)
            ]
            registered = {
                "root_identity": [root_row["device"], root_row["inode"]],
                "entry_count": len(entries),
                "total_bytes": sum(row["bytes"] for row in entries if row["kind"] == "file"),
                "manifest_digest": _canonical_digest(entries), "entries": entries,
            }
        if claim != registered:
            raise ProviderError("previous snapshot recovery claim differs from its durable payload")
        if not _lexists(snapshot_root / relative):
            _assert_plain_ancestry(target, target_root.resolve(strict=True), "restored snapshot target")
            actual = (
                _provider_cache.regular_file_cleanup_identity(target)
                if kind == "file" else _tree_cleanup_identity(target)
            )
            if actual != registered:
                raise ProviderError("consumed previous snapshot payload is not intact at its fixed target")
            sources[relative] = target
            residual = _cleanup_identity_without_subtree(residual, relative)
    if _tree_cleanup_identity(snapshot_root) != residual:
        raise ProviderError("previous snapshot residual differs from its durable restoration projection")
    return sources, residual


def _load_previous_snapshot(
    snapshot_root: Path, target_root: Path, active_installation_id: str,
    skills: list[dict[str, str]], *, recovery_cleanup_identity: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not snapshot_root.is_dir() or _is_indirect(snapshot_root):
        raise ProviderError("previous installation snapshot is missing or indirect")
    _assert_plain_ancestry(snapshot_root, target_root.resolve(strict=True), "previous installation snapshot")
    manifest_path = snapshot_root / SNAPSHOT_MANIFEST
    if not manifest_path.is_file() or _is_indirect(manifest_path):
        raise ProviderError("previous installation snapshot manifest is missing or indirect")
    manifest = _load_json(manifest_path, "previous installation snapshot")
    if (
        manifest.get("schema_version") != "wuyong-provider-install-snapshot/v1"
        or manifest.get("target_root") != str(target_root.resolve(strict=True))
        or manifest.get("active_installation_id") != active_installation_id
        or not manifest.get("previous_installation_id")
    ):
        raise ProviderError("previous installation snapshot identity does not bind the active installation")
    restored_sources = (
        _previous_snapshot_recovery_identity(snapshot_root, target_root, recovery_cleanup_identity, skills)[0]
        if recovery_cleanup_identity is not None else {}
    )
    payload = snapshot_root / "payload"
    runtime_path = restored_sources.get("payload/" + RUNTIME_MANIFEST, payload / RUNTIME_MANIFEST)
    receipt_path = restored_sources.get("payload/" + INSTALL_RECEIPT, payload / INSTALL_RECEIPT)
    metadata_root = restored_sources.get("payload/metadata", payload / "metadata")
    for path, label in (
        (runtime_path, "snapshot runtime manifest"),
        (receipt_path, "snapshot install receipt"),
        (metadata_root, "snapshot identity metadata"),
    ):
        ancestry_root = target_root if path in restored_sources.values() else snapshot_root
        _assert_plain_ancestry(path, ancestry_root.resolve(strict=True), label)
    if (
        not runtime_path.is_file()
        or _is_indirect(runtime_path)
        or _file_sha256(runtime_path) != manifest.get("runtime_sha256")
        or runtime_path.stat().st_size != int(manifest.get("runtime_bytes", -1))
        or list(_path_identity(runtime_path))
        != [int(manifest.get("runtime_device", -1)), int(manifest.get("runtime_inode", -1))]
        or not receipt_path.is_file()
        or _is_indirect(receipt_path)
        or _file_sha256(receipt_path) != manifest.get("receipt_sha256")
        or receipt_path.stat().st_size != int(manifest.get("receipt_bytes", -1))
        or list(_path_identity(receipt_path))
        != [int(manifest.get("receipt_device", -1)), int(manifest.get("receipt_inode", -1))]
        or not metadata_root.is_dir()
        or _tree_identity(metadata_root) != manifest.get("metadata_identity")
        or _tree_cleanup_identity(metadata_root) != manifest.get("metadata_cleanup_identity")
    ):
        raise ProviderError("previous installation snapshot metadata integrity mismatch")
    previous_runtime = _load_json(runtime_path, "snapshot Provider runtime")
    previous_receipt = _load_json(receipt_path, "snapshot install receipt")
    previous_catalog_path = metadata_root / CATALOG_PATH.name
    repository_contract_root = payload / "repository-contracts"
    previous_lock_path = repository_contract_root / LOCK_PATH.name
    previous_compatibility_path = repository_contract_root / COMPATIBILITY_PATH.name
    for contract_path, label in (
        (previous_catalog_path, "snapshot Provider Catalog"),
        (previous_lock_path, "snapshot Provider Lock"),
        (previous_compatibility_path, "snapshot Compatibility Matrix"),
    ):
        if not contract_path.is_file() or _is_indirect(contract_path):
            raise ProviderError(f"{label} is missing or indirect")
    previous_catalog = _load_json(previous_catalog_path, "snapshot Provider Catalog")
    previous_lock = _load_json(previous_lock_path, "snapshot Provider Lock")
    previous_compatibility = _load_json(previous_compatibility_path, "snapshot Compatibility Matrix")
    previous_provider_ids = _generation_provider_ids(previous_runtime)
    validate_contracts(previous_catalog, previous_lock, previous_compatibility, required_provider_ids=previous_provider_ids)
    if (
        _file_sha256(previous_lock_path) != manifest.get("repository_lock_sha256")
        or _file_sha256(previous_compatibility_path) != manifest.get("repository_compatibility_sha256")
        or
        previous_runtime.get("catalog_digest") != _canonical_digest(previous_catalog)
        or previous_runtime.get("lock_digest") != _canonical_digest(previous_lock)
        or previous_runtime.get("compatibility_digest") != _canonical_digest(previous_compatibility)
    ):
        raise ProviderError("previous installation snapshot contracts do not bind its runtime")
    previous_id = manifest["previous_installation_id"]
    if previous_runtime.get("installation_id") != previous_id or previous_receipt.get("installation_id") != previous_id:
        raise ProviderError("previous installation snapshot payload identity mismatch")
    providers = manifest.get("providers")
    if not isinstance(providers, list) or {str(row.get("id")) for row in providers if isinstance(row, dict)} != set(previous_provider_ids):
        raise ProviderError("previous installation snapshot Provider inventory mismatch")
    runtime_rows = {
        str(row.get("id")): row
        for row in previous_runtime.get("providers", [])
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    if set(runtime_rows) != set(previous_provider_ids):
        raise ProviderError("previous installation snapshot runtime Provider inventory mismatch")
    for row in providers:
        provider_id = str(row.get("id") or "")
        target_relative = str(row.get("target_relative") or "")
        target = _snapshot_target(target_root, target_relative, "snapshot Provider target")
        target_parts = Path(target_relative).parts
        canonical_target = _is_canonical_provider_relative(tuple(target_parts), provider_id)
        if not canonical_target:
            raise ProviderError(f"previous installation snapshot Provider target is outside its canonical layout: {provider_id}")
        runtime_target = Path(str(runtime_rows[provider_id].get("runtime_root") or ""))
        if Path(os.path.abspath(runtime_target)) != target:
            raise ProviderError(f"previous installation snapshot Provider target mismatch: {provider_id}")
        source = _snapshot_target(snapshot_root, str(row.get("snapshot_relative") or ""), "snapshot Provider payload")
        _assert_plain_ancestry(source, snapshot_root.resolve(strict=True), "snapshot Provider payload")
        observed_source = restored_sources.get(str(row["snapshot_relative"]), source)
        if (
            not observed_source.is_dir()
            or _tree_identity(observed_source) != row.get("identity")
            or _tree_cleanup_identity(observed_source) != row.get("cleanup_identity")
        ):
            raise ProviderError(f"previous installation snapshot Provider integrity mismatch: {provider_id}")
        row["target"] = str(target)
        row["source"] = str(source)
    expected_names = {row["name"] for row in skills}
    snapshot_skills = manifest.get("skills")
    if not isinstance(snapshot_skills, list) or {str(row.get("name")) for row in snapshot_skills if isinstance(row, dict)} != expected_names:
        raise ProviderError("previous installation snapshot Skill inventory mismatch")
    for row in snapshot_skills:
        name = str(row.get("name") or "")
        if row.get("target_relative") != name or Path(name).name != name:
            raise ProviderError("previous installation snapshot Skill target is unsafe")
        row["target"] = str(target_root / name)
        if row.get("kind") == "directory":
            source = _snapshot_target(snapshot_root, str(row.get("snapshot_relative") or ""), "snapshot Skill payload")
            _assert_plain_ancestry(source, snapshot_root.resolve(strict=True), "snapshot Skill payload")
            observed_source = restored_sources.get(str(row["snapshot_relative"]), source)
            if (
                not observed_source.is_dir()
                or _tree_identity(observed_source) != row.get("identity")
                or _tree_cleanup_identity(observed_source) != row.get("cleanup_identity")
            ):
                raise ProviderError(f"previous installation snapshot Skill integrity mismatch: {name}")
            row["source"] = str(source)
        elif row.get("kind") == "repository-symlink":
            expected = (ROOT / next(item["path"] for item in skills if item["name"] == name)).resolve(strict=True)
            if row.get("link_source") != str(expected):
                raise ProviderError(f"previous installation snapshot Skill link identity mismatch: {name}")
        else:
            raise ProviderError(f"previous installation snapshot Skill kind is unsupported: {name}")
    manifest["runtime_source"] = str(payload / RUNTIME_MANIFEST)
    manifest["receipt_source"] = str(payload / INSTALL_RECEIPT)
    manifest["metadata_source"] = str(payload / "metadata")
    manifest["repository_lock_source"] = str(previous_lock_path)
    manifest["repository_compatibility_source"] = str(previous_compatibility_path)
    return manifest


def _load_visible_skill_migration() -> Any:
    path = ROOT / "scripts" / "migrate_visible_skills.py"
    spec = importlib.util.spec_from_file_location("_wuyong_provider_visible_skill_migration", path)
    if spec is None or spec.loader is None:
        raise ProviderError(f"visible Skill migration owner could not be loaded: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _assert_replaceable_provider_target(target_root: Path, provider_id: str, target: Path) -> None:
    if not _lexists(target):
        return
    if not target.is_dir() or _is_indirect(target):
        raise ProviderError(f"existing Provider target is not a plain managed directory: {target}")
    managed_root = target_root / MANAGED_DIRECTORY
    runtime_path = managed_root / RUNTIME_MANIFEST
    resolver = _load_provider_resolver()
    try:
        resolved = (
            resolver.validate_managed_generation(target_root, provider_id)
            if runtime_path.is_file()
            else resolver.resolve_provider(target_root, provider_id)
        )
    except Exception as exc:
        if provider_id != "archify" or runtime_path.is_file():
            raise ProviderError(
                f"existing Provider target is not bound by the active runtime and receipt: {provider_id}"
            ) from exc
        raise ProviderError("legacy Archify target failed its upstream identity contract") from exc
    resolution = str(resolved.get("resolution") or "")
    resolved_root = Path(str(resolved.get("runtime_root") or "")).resolve(strict=True)
    if resolved_root != target.resolve(strict=True):
        raise ProviderError(f"existing Provider target differs from its bound runtime root: {provider_id}")
    if runtime_path.is_file() and resolution != "validated-generation":
        raise ProviderError(f"existing Provider target is not active-managed: {provider_id}")
    if runtime_path.is_file():
        receipt = _load_json(Path(resolved["install_receipt"]), f"replaceable Provider receipt {provider_id}")
        detail = receipt.get("detail")
        if not isinstance(detail, dict) or detail.get("payload_identity") != _provider_payload_identity(target):
            raise ProviderError(f"existing Provider target payload identity mismatch: {provider_id}")
    if not runtime_path.is_file() and (provider_id != "archify" or resolution != "legacy-managed"):
        raise ProviderError("only identity-validated legacy Archify can migrate without an active runtime")


class InstallTransaction(_LegacyCoordinatorMethods):
    def __init__(
        self,
        target_root: Path | dict[str, Any],
        catalog: dict[str, Any] | Any,
        lock: dict[str, Any] | None = None,
        compatibility: dict[str, Any] | None = None,
        specs: list[ProviderSpec] | None = None,
        skills: list[dict[str, str]] | None = None,
        *,
        install_mode: str = "copy",
        fail_at: str = "",
        snapshot_repository_contracts: tuple[Path, Path] | None = None,
    ) -> None:
        legacy_only = isinstance(target_root, dict) and hasattr(catalog, "codex_home") and lock is None
        if legacy_only:
            manifest = target_root
            context = catalog
            target_root = Path(context.codex_home)
            catalog = {}
            lock = {}
            compatibility = {}
            specs = []
            skills = []
        self.target_root = target_root
        self.managed_root = target_root / MANAGED_DIRECTORY
        self.catalog = catalog
        self.lock = lock or {}
        self.compatibility = compatibility or {}
        self.specs = specs or []
        self.skills = skills or []
        self.install_mode = install_mode
        self.fail_at = fail_at
        self.snapshot_repository_contracts = snapshot_repository_contracts
        self.transaction_id = uuid.uuid4().hex
        self.transaction_root = self.managed_root / f".transaction-{self.transaction_id[:12]}"
        self.backup_root = self.transaction_root / "backup"
        self.staged: list[StagedProvider] = []
        self.provider_targets: dict[str, Path] = {}
        self.skill_targets: dict[str, Path] = {}
        self.migrated_skill_targets: dict[str, Path] = {}
        self.committed_providers = False
        self.committed_skills = False
        self.old_runtime_present = False
        self.old_receipt_present = False
        self.old_metadata_present = False
        self.previous_snapshot_candidate = self.transaction_root / "previous-install-candidate"
        self.previous_snapshot_promoted = False
        self.old_previous_snapshot_present = False
        self.legacy_report: dict[str, Any] = {
            "status": "skipped",
            "mode": "ensure",
            "providers": [],
            "exit_code": 0,
            "installation_id": self.transaction_id,
        }
        self.cache_report: dict[str, Any] = {"status": "not-requested"}
        self.path_budget_report: dict[str, Any] = {"status": "not-applicable"}
        self._legacy_only = legacy_only
        self._begun = False
        self._lock_nonce = ""
        self._journal_state_name = "created"
        self._initial_installation_present = False
        self._contract_activation: dict[str, Any] | None = None
        self._initialize_legacy(
            manifest if legacy_only else _legacy_adapters.load_manifest(),
            context if legacy_only else _legacy_adapters.build_context(
                argparse.Namespace(home=None, codex_home=None, scope="user")
            ),
            installation_id=self.transaction_id,
            defer_finalize=True,
        )

    def begin(self) -> None:
        process_identity = _process_start_identity(os.getpid())
        if not process_identity:
            raise ProviderError("cannot establish the installer process start identity")
        _assert_plain_existing_ancestry(self.target_root, "Skill install root")
        if _lexists(self.target_root) and (_is_indirect(self.target_root) or not self.target_root.is_dir()):
            raise ProviderError(f"Skill install root is not a plain directory: {self.target_root}")
        if _lexists(self.managed_root) and _is_indirect(self.managed_root):
            raise ProviderError(f"managed Provider root is indirect: {self.managed_root}")
        self.target_root.mkdir(parents=True, exist_ok=True)
        self.managed_root.mkdir(parents=True, exist_ok=True)
        _assert_plain_ancestry(self.managed_root, self.target_root.resolve(strict=False), "managed Provider root")
        lock = self.managed_root / INSTALL_LOCK
        if _lexists(lock):
            raise ProviderError(f"another Provider installation transaction is active: {lock}")
        self._lock_nonce = uuid.uuid4().hex
        self.transaction_root.mkdir()
        transaction_root_identity = _path_identity(self.transaction_root)
        legacy_stage_root = self.transaction_root / "legacy-stage"
        legacy_stage_root.mkdir()
        legacy_stage_provider_identities: dict[str, list[int]] = {}
        for provider_id in self._legacy_selected_provider_ids:
            if provider_id not in self.providers or Path(provider_id).name != provider_id:
                raise ProviderError(f"legacy Provider selection is not canonical: {provider_id}")
            provider_stage = legacy_stage_root / provider_id
            provider_stage.mkdir()
            legacy_stage_provider_identities[provider_id] = list(_path_identity(provider_stage))
        legacy_stage_root_identity = list(_path_identity(legacy_stage_root))
        skill_stage_root = self.transaction_root / "skill-stage"
        skill_stage_root.mkdir()
        skill_stage_root_identity = list(_path_identity(skill_stage_root))
        skill_stage_cleanup_identity = _tree_cleanup_identity(skill_stage_root)
        provider_stage_root = self.transaction_root / "s"
        provider_stage_root.mkdir()
        provider_stage_root_identity = list(_path_identity(provider_stage_root))
        # Register the entire private verification layout before publishing a lock.
        # A failed command may only clean the last successfully recorded manifest.
        post_verify_root = self.transaction_root / "post-commit-verification"
        post_verify_root.mkdir()
        verification_provider_ids: set[str] = set()
        for spec in self.specs:
            provider_id = spec.provider_id
            if (
                provider_id in verification_provider_ids
                or provider_id in {"", ".", ".."}
                or Path(provider_id).name != provider_id
            ):
                raise ProviderError(f"Provider verification selection is not canonical: {provider_id}")
            verification_provider_ids.add(provider_id)
            verification_root = post_verify_root / provider_id
            verification_root.mkdir()
            (verification_root / "provider-home").mkdir()
            (verification_root / "provider-temp").mkdir()
        post_commit_cleanup_identity = _tree_cleanup_identity(post_verify_root)
        lock_candidate = self.transaction_root / "lock-candidate"
        lock_candidate.mkdir()
        lock_root_identity = _path_identity(lock_candidate)
        primary_journal_identity = _write_json_atomic_new(
            self.transaction_root / TRANSACTION_MARKER,
            {},
        )
        secondary_journal_identity = _write_json_atomic_new(
            self.transaction_root / TRANSACTION_JOURNAL_SECONDARY,
            {},
        )
        journal_slot_identities = {
            TRANSACTION_MARKER: [
                int(primary_journal_identity["device"]),
                int(primary_journal_identity["inode"]),
            ],
            TRANSACTION_JOURNAL_SECONDARY: [
                int(secondary_journal_identity["device"]),
                int(secondary_journal_identity["inode"]),
            ],
        }
        marker = {
            "schema_version": "wuyong-provider-install-transaction/v1",
            "transaction_id": self.transaction_id,
            "target_root": str(self.target_root),
            "transaction_root": str(self.transaction_root),
            "transaction_root_identity": list(transaction_root_identity),
            "lock_root_identity": list(lock_root_identity),
            "lock_nonce": self._lock_nonce,
            "owner_pid": os.getpid(),
            "owner_process_start_identity": process_identity,
            "journal_slot_identities": journal_slot_identities,
            "legacy_selected_provider_ids": list(self._legacy_selected_provider_ids),
            "legacy_selection_is_default": self._legacy_selection_is_default,
            "legacy_stage_root_identity": legacy_stage_root_identity,
            "legacy_stage_provider_identities": legacy_stage_provider_identities,
            "skill_stage_root_identity": skill_stage_root_identity,
            "skill_stage_cleanup_identity": skill_stage_cleanup_identity,
            "post_commit_cleanup_identity": post_commit_cleanup_identity,
            "provider_stage_root_identity": provider_stage_root_identity,
            "state": "begun",
            "initial_installation_present": False,
            "legacy_claims": [],
            "provider_claims": [],
            "transaction_payload_identity": _transaction_payload_identity(self.transaction_root),
            "created_at": _utc_now(),
        }
        immutable_owner = {
            "schema_version": "wuyong-provider-install-owner/v1",
            "transaction_id": self.transaction_id,
            "target_root": str(self.target_root),
            "transaction_root": str(self.transaction_root),
            "transaction_root_identity": list(transaction_root_identity),
            "lock_root_identity": list(lock_root_identity),
            "lock_nonce": self._lock_nonce,
            "owner_pid": os.getpid(),
            "owner_process_start_identity": process_identity,
            "journal_slot_identities": journal_slot_identities,
            "legacy_selected_provider_ids": list(self._legacy_selected_provider_ids),
            "legacy_selection_is_default": self._legacy_selection_is_default,
            "legacy_stage_root_identity": legacy_stage_root_identity,
            "legacy_stage_provider_identities": legacy_stage_provider_identities,
            "skill_stage_root_identity": skill_stage_root_identity,
            "provider_stage_root_identity": provider_stage_root_identity,
            "legacy_targets": {
                "cli-anything": str(self.context.codex_home / "skills" / "cli-anything"),
            },
            "legacy_codex_home": str(self.context.codex_home),
            "legacy_home": str(self.context.home),
            "legacy_platform": self.context.platform,
            "created_at": marker["created_at"],
        }
        marker["immutable_owner"] = immutable_owner
        marker["journal_generation"] = 0
        initial_raw = (json.dumps(marker, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        try:
            _provider_cache.rewrite_regular_file_exact(
                self.transaction_root / TRANSACTION_MARKER,
                initial_raw,
                expected_identity=tuple(journal_slot_identities[TRANSACTION_MARKER]),
            )
            self._test_pause("begin-journal-ready")
            lock_owner_file_identity = _write_json_atomic_new(
                lock_candidate / TRANSACTION_OWNER,
                immutable_owner,
            )
            marker["lock_owner_file_identity"] = lock_owner_file_identity
            _write_json_atomic_replace(self.transaction_root / TRANSACTION_MARKER, marker)
            self._test_pause("begin-lock-candidate-ready")
            _provider_cache.claim_path_no_replace(
                lock_candidate,
                lock,
                expected_source_identity=lock_root_identity,
            )
        except BaseException:
            # Before the canonical lock is claimed there is no independent
            # durable authority for destructive cleanup.  Preserve any
            # partial private directory; it cannot block a new transaction.
            raise
        self._begun = True
        self._journal_state_name = "begun"
        self._test_pause("begin-lock-claimed")

    def _journal_state(self, state_name: str, **extra: Any) -> None:
        if not self._begun:
            return
        transaction_marker = self.transaction_root / TRANSACTION_MARKER
        current = _load_json(transaction_marker, "Provider transaction journal")
        durable_payload_identity = current.get("transaction_payload_identity")
        observed_payload_identity = _transaction_payload_identity(self.transaction_root)
        if not isinstance(durable_payload_identity, dict) or observed_payload_identity != durable_payload_identity:
            raise ProviderError(
                f"Provider transaction payload changed outside its registered operation before {state_name}"
            )
        self._write_journal_state(current, state_name, observed_payload_identity, extra)

    def _write_journal_state(
        self,
        current: dict[str, Any],
        state_name: str,
        observed_payload_identity: dict[str, Any],
        extra: dict[str, Any],
    ) -> None:
        transaction_marker = self.transaction_root / TRANSACTION_MARKER
        claims = []
        for provider_id, row in sorted(self._pending_legacy_claim_intents.items()):
            persisted = dict(row)
            ownership = self._pending_install_rollbacks.get(provider_id)
            if ownership is not None and _install_ownership_matches(ownership):
                persisted["payload_identity"] = _filtered_tree_identity(
                    ownership.target,
                    {_legacy_adapters.INSTALL_TRANSACTION_MARKER},
                )
            claims.append(persisted)
        existing_provider_claims = current.get("provider_claims")
        provider_claim_map = {
            str(row.get("provider_id") or ""): row
            for row in existing_provider_claims or []
            if isinstance(row, dict) and row.get("provider_id")
        }
        provider_claims = [provider_claim_map[key] for key in sorted(provider_claim_map)]
        current.update(
            {
                "state": state_name,
                "initial_installation_present": self._initial_installation_present,
                "legacy_claims": claims,
                "provider_claims": provider_claims,
                "transaction_payload_identity": observed_payload_identity,
                "updated_at": _utc_now(),
            }
        )
        current.update(extra)
        _write_json_atomic_replace(transaction_marker, current)
        self._journal_state_name = state_name

    def _test_pause(self, state_name: str) -> None:
        _test_pause_point(state_name)

    def stage_providers(self, prepared_root: Path | None, offline_cache: Path | None, node: Path) -> None:
        stage_root = self.transaction_root / "s"
        marker = _load_json(
            self.transaction_root / TRANSACTION_MARKER,
            "Provider transaction stage intent",
        )
        raw_stage_identity = marker.get("provider_stage_root_identity")
        if (
            not isinstance(raw_stage_identity, list)
            or len(raw_stage_identity) != 2
            or _is_indirect(stage_root)
            or not stage_root.is_dir()
            or _path_identity(stage_root)
            != (int(raw_stage_identity[0]), int(raw_stage_identity[1]))
            or any(stage_root.iterdir())
        ):
            raise ProviderError("Provider staging root changed before staging")
        if offline_cache is not None:
            cache_view = self.transaction_root / "cache-view"
            try:
                verified_cache = _provider_cache.load_and_verify(offline_cache, self.lock)
            except (PermissionError, _provider_cache.CacheError) as exc:
                raise ProviderError(str(exc)) from exc
            self._journal_state(
                "cache-materialization-started",
                cache_materialization={
                    "nonce": self.transaction_id,
                    "destination": str(cache_view),
                    "staging_parent": str(self.transaction_root / "cache-view-stage"),
                    "lock_digest": _canonical_digest(self.lock),
                    "cache_root": str(verified_cache["cache_root"]),
                    "cache_id": str(verified_cache["cache_id"]),
                    "manifest_digest": str(verified_cache["manifest_digest"]),
                },
            )
            def record_cache_directory_identities(values: dict[str, Any]) -> None:
                current_marker = _load_json(
                    self.transaction_root / TRANSACTION_MARKER,
                    "Provider transaction cache materialization intent",
                )
                record = dict(current_marker.get("cache_materialization") or {})
                record.update(values)
                self._journal_state(
                    "cache-materialization-started",
                    cache_materialization=record,
                )
            offline_cache, self.cache_report = _controlled_cache_view(
                offline_cache,
                self.lock,
                cache_view,
                materialization_nonce=self.transaction_id,
                expected_cache_id=str(verified_cache["cache_id"]),
                expected_manifest_digest=str(verified_cache["manifest_digest"]),
                identity_callback=record_cache_directory_identities,
            )
            if (
                self.cache_report.get("cache_id") != verified_cache["cache_id"]
                or self.cache_report.get("manifest_digest") != verified_cache["manifest_digest"]
                or self.cache_report.get("lock_digest") != _canonical_digest(self.lock)
            ):
                raise ProviderError("controlled cache materialization receipt does not match preflight identity")
            current_marker = _load_json(
                self.transaction_root / TRANSACTION_MARKER,
                "Provider transaction cache materialization journal",
            )
            materialization_record = dict(current_marker.get("cache_materialization") or {})
            materialization_record["directory_identities"] = self.cache_report.get("directory_identities")
            materialization_record["file_identities"] = self.cache_report.get("file_identities")
            self._journal_state(
                "cache-materialized",
                cache_materialization=materialization_record,
            )
        for spec in self.specs:
            staged = _stage_provider(
                spec,
                stage_root,
                prepared_root=prepared_root,
                offline_cache=offline_cache,
                node=node,
                fail_at=self.fail_at,
            )
            self.staged.append(staged)
        if {child.name for child in stage_root.iterdir()} != {spec.stage_directory for spec in self.specs}:
            raise ProviderError("Provider staging produced an unregistered entry")
        for staged in self.staged:
            detail = staged.receipt.get("detail") if isinstance(staged.receipt.get("detail"), dict) else {}
            expected_payload = detail.get("payload_identity")
            if isinstance(expected_payload, dict) and _provider_payload_identity(staged.payload_root) != expected_payload:
                raise ProviderError(f"{staged.spec.provider_id}: staged payload differs from its Provider receipt")
        provider_claims = [
            {
                "provider_id": staged.spec.provider_id,
                "stage_directory": staged.spec.stage_directory,
                "target": str(_provider_target(self.managed_root, staged.spec)),
                "payload_identity": _provider_payload_identity(staged.payload_root),
                "target_cleanup_identity": _tree_cleanup_identity(staged.payload_root),
                "stage_cleanup_identity": _tree_cleanup_identity(staged.payload_root.parent),
            }
            for staged in self.staged
        ]
        self._journal_state(
            "providers-staged",
            provider_stage_root_identity=list(_path_identity(stage_root)),
            provider_claims=provider_claims,
        )

    def capture_previous_installation(self) -> None:
        if not self.skills:
            return
        stable = self.managed_root / PREVIOUS_INSTALL
        manifest = _capture_installation_snapshot(
            self.target_root,
            self.previous_snapshot_candidate,
            self.skills,
            active_installation_id=self.transaction_id,
            repository_contract_sources=self.snapshot_repository_contracts,
        )
        if manifest is None:
            self._initial_installation_present = False
            self._journal_state("snapshot-captured")
            if _lexists(stable):
                raise ProviderError("orphaned previous installation snapshot has no active installation")
            return
        self._initial_installation_present = True
        self._journal_state(
            "snapshot-captured",
            previous_snapshot_cleanup_identity=_tree_cleanup_identity(self.previous_snapshot_candidate),
        )
        if _lexists(stable):
            _load_previous_snapshot(stable, self.target_root, manifest["previous_installation_id"], self.skills)

    def _promote_previous_snapshot(self) -> bool:
        if not self.previous_snapshot_candidate.is_dir():
            return False
        stable = self.managed_root / PREVIOUS_INSTALL
        old_previous_identity = _tree_cleanup_identity(stable) if _lexists(stable) else None
        self._journal_state(
            "snapshot-promotion-started",
            old_previous_snapshot_cleanup_identity=old_previous_identity,
        )
        self.old_previous_snapshot_present = self._backup(
            stable,
            Path("previous-install-generation"),
        )
        self._journal_state("snapshot-old-backed-up")
        marker = _load_json(
            self.transaction_root / TRANSACTION_MARKER,
            "Provider snapshot promotion journal",
        )
        snapshot_identity = marker.get("previous_snapshot_cleanup_identity")
        root_identity = snapshot_identity.get("root_identity") if isinstance(snapshot_identity, dict) else None
        if not isinstance(root_identity, list) or len(root_identity) != 2:
            raise ProviderError("previous installation snapshot has no durable source identity")
        _provider_cache.claim_path_no_replace(
            self.previous_snapshot_candidate,
            stable,
            expected_source_identity=(int(root_identity[0]), int(root_identity[1])),
        )
        self.previous_snapshot_promoted = True
        self._journal_state("snapshot-promoted")
        return True

    def verify_providers(self) -> None:
        if [item.spec.provider_id for item in self.staged] != [item.provider_id for item in self.specs]:
            raise ProviderError("Provider verification requires the complete staged Provider group")

        def claim_rows() -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, dict[str, Any]]]:
            current = _load_json(
                self.transaction_root / TRANSACTION_MARKER,
                "Provider verification journal",
            )
            rows = current.get("provider_claims")
            if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
                raise ProviderError("Provider verification claims are malformed")
            mapped = {str(row.get("provider_id") or ""): dict(row) for row in rows}
            if len(mapped) != len(rows) or set(mapped) != {spec.provider_id for spec in self.specs}:
                raise ProviderError("Provider verification claims are incomplete or duplicated")
            return current, [dict(row) for row in rows], mapped

        def updated_claim_rows(
            provider_id: str,
            stage_identity: dict[str, Any],
            verification_identity: dict[str, Any],
            verification_status: str,
        ) -> list[dict[str, Any]]:
            _current, rows, _mapped = claim_rows()
            updated: list[dict[str, Any]] = []
            for row in rows:
                candidate = dict(row)
                if candidate.get("provider_id") == provider_id:
                    candidate.update(
                        {
                            "stage_cleanup_identity": stage_identity,
                            "verification_state_cleanup_identity": verification_identity,
                            "verification_status": verification_status,
                        }
                    )
                updated.append(candidate)
            return updated

        for staged in self.staged:
            work_root = staged.payload_root.parent
            provisional = work_root / "provisional-receipt.json"
            _current, _rows, mapped = claim_rows()
            claim = mapped[staged.spec.provider_id]
            baseline = claim.get("stage_cleanup_identity")
            if not isinstance(baseline, dict) or _tree_cleanup_identity(work_root) != baseline:
                raise ProviderError(
                    f"{staged.spec.provider_id}: Provider verification baseline changed before execution"
                )
            direct_children = _provider_verification_direct_children(baseline)
            if not {"payload", provisional.name, "verification-state"}.issubset(direct_children):
                raise ProviderError(
                    f"{staged.spec.provider_id}: Provider verification baseline lacks required staging objects"
                )
            verification_row = _cleanup_manifest_entry(
                baseline,
                "verification-state",
                "directory",
            )
            output_policy = {
                "root": str(work_root / "verification-state"),
                "root_identity": [
                    int(verification_row["device"]),
                    int(verification_row["inode"]),
                ],
                "max_entries": MAX_VERIFICATION_ENTRIES,
                "max_files": MAX_VERIFICATION_FILES,
                "max_directories": MAX_VERIFICATION_DIRECTORIES,
                "max_total_bytes": MAX_OUTPUT_BYTES,
                "max_depth": MAX_VERIFICATION_DEPTH,
                "max_relative_path": MAX_VERIFICATION_RELATIVE_PATH,
                "max_absolute_path": WINDOWS_PROVIDER_PATH_BUDGET,
                "indirect_paths": "forbidden",
                "special_files": "forbidden",
            }
            intent: dict[str, Any] = {
                "provider_id": staged.spec.provider_id,
                "stage_directory": staged.spec.stage_directory,
                "work_root": str(work_root),
                "direct_children": direct_children,
                "baseline_manifest_digest": str(baseline.get("manifest_digest") or ""),
                "verification_output_policy": output_policy,
                "phase": "ready",
            }
            self._journal_state(
                "providers-staged",
                provider_verification_intent=intent,
            )

            def record_process_started(process_record: dict[str, Any]) -> None:
                intent.update(
                    {
                        "phase": "running",
                        "active_process": dict(process_record),
                        "process_tree_closed": False,
                    }
                )
                self._journal_state(
                    "providers-staged",
                    provider_verification_intent=dict(intent),
                )

            def record_process_closed(process_record: dict[str, Any]) -> None:
                closed_record = dict(intent.get("active_process") or {})
                closed_record.update(process_record)
                intent.update(
                    {
                        "phase": "process-closed",
                        "active_process": closed_record,
                        "process_tree_closed": True,
                    }
                )
                self._journal_state(
                    "providers-staged",
                    provider_verification_intent=dict(intent),
                )

            directory_guard = _ProviderVerificationDirectoryGuard()
            try:
                current_marker, _rows, _mapped = claim_rows()
                transaction_identity = current_marker.get("transaction_root_identity")
                stage_root_identity = current_marker.get("provider_stage_root_identity")
                work_root_identity = baseline.get("root_identity")
                if any(
                    not isinstance(value, list) or len(value) != 2
                    for value in (transaction_identity, stage_root_identity, work_root_identity)
                ):
                    raise ProviderError("Provider verification directory identities are incomplete")
                directory_guard.pin(
                    self.transaction_root,
                    (int(transaction_identity[0]), int(transaction_identity[1])),
                )
                directory_guard.pin(
                    self.transaction_root / "s",
                    (int(stage_root_identity[0]), int(stage_root_identity[1])),
                )
                directory_guard.pin(
                    work_root,
                    (int(work_root_identity[0]), int(work_root_identity[1])),
                )
                for relative in (
                    "verification-state",
                    "verification-state/provider-home",
                    "verification-state/provider-temp",
                ):
                    row = _cleanup_manifest_entry(baseline, relative, "directory")
                    directory_guard.pin(
                        work_root / Path(relative),
                        (int(row["device"]), int(row["inode"])),
                    )
                _verify_provider(
                    staged,
                    fail_at=self.fail_at,
                    publish_provisional=False,
                    directory_guard=directory_guard,
                    process_started=record_process_started,
                    process_closed=record_process_closed,
                )
                self._test_pause(
                    f"provider-verification-output:{staged.spec.provider_id}"
                )
            except Exception as exc:
                observed, verification_identity = _validated_provider_verification_stage(
                    work_root,
                    baseline,
                    direct_children=direct_children,
                    output_policy=output_policy,
                    expected_provisional=None,
                    allow_baseline_provisional=True,
                )
                if observed == baseline:
                    self._journal_state(
                        "providers-staged",
                        provider_verification_intent=None,
                    )
                    raise
                if (
                    isinstance(exc, _ProviderVerificationCommandFailure)
                    and exc.process_tree_closed is True
                ):
                    intent = dict(intent)
                    intent.update(
                        {
                            "phase": "failed-output-recorded",
                            "process_tree_closed": True,
                            "failed_command": {
                                "exit_code": exc.result.returncode,
                                "timed_out": exc.result.timed_out,
                                "truncated": exc.result.truncated,
                                "background_processes_started": exc.result.background_processes_started,
                            },
                        }
                    )
                    self._journal_state(
                        "providers-staged",
                        provider_claims=updated_claim_rows(
                            staged.spec.provider_id,
                            observed,
                            verification_identity,
                            "failed",
                        ),
                        provider_verification_intent=intent,
                    )
                    raise

                diagnostic = {
                    "provider_id": staged.spec.provider_id,
                    "verification_entry_count": int(verification_identity.get("entry_count", -1)),
                    "verification_total_bytes": int(verification_identity.get("total_bytes", -1)),
                    "observed_stage_manifest_digest": str(observed.get("manifest_digest") or ""),
                    "reason": _bounded_verification_diagnostic(str(exc)),
                }
                intent = dict(intent)
                intent.update(
                    {
                        "phase": "abandoned-interrupted-output",
                        "diagnostic": diagnostic,
                    }
                )
                # The verification directory pins have served their purpose;
                # on Windows their share mode intentionally blocks child-name
                # publication in the transaction root.  Release them only
                # after the output identity above is fixed, before publishing
                # the immutable diagnostic receipts.
                directory_guard.close()

                def advance_failure_receipt(extra: dict[str, Any]) -> dict[str, Any]:
                    self._journal_state("providers-staged", **extra)
                    return _load_json(
                        self.transaction_root / TRANSACTION_MARKER,
                        "abandoned Provider failure receipt journal",
                    )

                receipt_marker = _load_json(
                    self.transaction_root / TRANSACTION_MARKER,
                    "Provider verification failure receipt journal",
                )
                receipt_marker, failure_receipt = (
                    _ensure_abandoned_verification_failure_receipts(
                        transaction_root=self.transaction_root,
                        managed_root=self.managed_root,
                        target_root=self.target_root,
                        transaction_id=self.transaction_id,
                        provider_id=staged.spec.provider_id,
                        diagnostic=diagnostic,
                        error=str(exc),
                        marker=receipt_marker,
                        advance=advance_failure_receipt,
                    )
                )
                self._journal_state(
                    "abandoned-provider-verification",
                    provider_verification_intent=intent,
                    abandoned_reason="Provider verification output was preserved without cleanup authority",
                )
                abandoned_marker = _load_json(
                    self.transaction_root / TRANSACTION_MARKER,
                    "abandoned Provider verification journal",
                )
                released = self.transaction_root / "released-install-lock"
                if _lexists(released):
                    raise ProviderError(
                        "abandoned Provider verification released-lock target already exists"
                    )
                _release_install_lock_exact(
                    self.managed_root / INSTALL_LOCK,
                    released,
                    abandoned_marker,
                )
                self._begun = False
                abandoned_report = dict(failure_receipt)
                abandoned_report.update(
                    {
                        "status": "abandoned-provider-verification",
                        "transaction_id": self.transaction_id,
                        "transaction_root": str(self.transaction_root),
                    }
                )
                raise _ProviderVerificationAbandoned(
                    abandoned_report
                ) from exc
            finally:
                directory_guard.close()

            if _provider_payload_identity(staged.payload_root) != claim.get("payload_identity"):
                raise ProviderError(
                    f"{staged.spec.provider_id}: Provider verification changed the staged payload"
                )
            observed, verification_identity = _validated_provider_verification_stage(
                work_root,
                baseline,
                direct_children=direct_children,
                output_policy=output_policy,
                expected_provisional=None,
                allow_baseline_provisional=True,
            )
            self._journal_state(
                "providers-staged",
                provider_claims=updated_claim_rows(
                    staged.spec.provider_id,
                    observed,
                    verification_identity,
                    "verified",
                ),
                provider_verification_intent=None,
            )

        _current, verified_claims, verified_map = claim_rows()
        if any(verified_map[spec.provider_id].get("verification_status") != "verified" for spec in self.specs):
            raise ProviderError("Provider verification did not durably complete the full group")
        self._journal_state(
            "providers-verified-recorded",
            provider_claims=verified_claims,
            provider_verification_intent=None,
        )

    def ensure_legacy_providers(self, *, scope: str, offline: bool) -> dict[str, Any]:
        """Run legacy static adapters under this transaction's rollback owner."""

        namespace = argparse.Namespace(home=None, codex_home=None, scope=scope)
        context = _legacy_adapters.build_context(namespace)
        for label, path in (
            ("legacy Provider home", context.home),
            ("legacy Provider Codex home", context.codex_home),
            ("legacy CLI-Anything parent", context.codex_home / "skills"),
        ):
            _assert_plain_existing_ancestry(path, label)
        self._initialize_legacy(
            _legacy_adapters.load_manifest(),
            context,
            installation_id=self.transaction_id,
            defer_finalize=True,
        )
        self.legacy_report = self.ensure(offline=offline)
        if int(self.legacy_report.get("exit_code", 1)) != 0:
            raise ProviderError(
                "required legacy Provider compatibility failed: "
                + json.dumps(self.legacy_report, ensure_ascii=False, sort_keys=True)
            )
        return self.legacy_report

    def _backup(self, target: Path, relative: Path, *, allow_indirect: bool = False) -> bool:
        if not _lexists(target):
            return False
        if _is_indirect(target) and not allow_indirect:
            raise ProviderError(f"refusing to replace an indirect managed target: {target}")
        backup = self.backup_root / relative
        marker = _load_json(
            self.transaction_root / TRANSACTION_MARKER,
            "Provider transaction backup journal",
        )
        # Skill backup is inside the Skill commit phase, including the next
        # backup after a prior candidate moved. Exact backup intents and object
        # identities remain durable in their existing fields throughout.
        raw_directories = marker.get("backup_directory_identities")
        if not isinstance(raw_directories, dict) or "." not in raw_directories:
            raise ProviderError("Provider transaction backup root has no durable identity")
        current = self.backup_root
        for index, part in enumerate(relative.parent.parts):
            current = current / part
            key = Path(*relative.parent.parts[: index + 1]).as_posix()
            raw_identity = raw_directories.get(key)
            if raw_identity is None:
                self._journal_state(
                    "skill-commit-started" if self.committed_skills else "backup-directory-intent",
                    backup_directory_intent=key,
                )
                current.mkdir()
                raw_directories[key] = list(_path_identity(current))
                self._journal_state(
                    "skill-commit-started" if self.committed_skills else "backup-directory-ready",
                    backup_directory_identities=dict(raw_directories),
                    backup_directory_intent=None,
                )
            elif (
                not isinstance(raw_identity, list)
                or len(raw_identity) != 2
                or _is_indirect(current)
                or not current.is_dir()
                or _path_identity(current) != (int(raw_identity[0]), int(raw_identity[1]))
            ):
                raise ProviderError(f"Provider transaction backup directory changed: {current}")
        if _lexists(backup):
            raise ProviderError(f"Provider transaction backup target already exists: {backup}")
        if _is_indirect(target):
            metadata = target.lstat()
            source_identity: dict[str, Any] = {
                "kind": "symlink",
                "device": int(metadata.st_dev),
                "inode": int(metadata.st_ino),
                "link_target": os.readlink(target),
            }
        elif target.is_dir():
            source_identity = {"kind": "directory", "cleanup_identity": _tree_cleanup_identity(target)}
        elif target.is_file():
            source_identity = {"kind": "file", **_provider_cache.regular_file_cleanup_identity(target)}
        else:
            raise ProviderError(f"Provider transaction backup source has unsupported type: {target}")
        claims = [dict(row) for row in marker.get("backup_claims") or [] if isinstance(row, dict)]
        claim = {
            "source": str(target),
            "backup": str(backup),
            "relative": relative.as_posix(),
            "state": "move-ready",
            **source_identity,
        }
        claims.append(claim)
        self._journal_state("skill-commit-started" if self.committed_skills else "backup-move-ready", backup_claims=claims)
        if source_identity["kind"] == "symlink":
            _provider_cache.claim_symlink_no_replace(
                target,
                backup,
                expected_source_identity=(
                    int(source_identity["device"]),
                    int(source_identity["inode"]),
                ),
            )
        else:
            expected = (
                tuple(source_identity["cleanup_identity"]["root_identity"])
                if source_identity["kind"] == "directory"
                else (int(source_identity["device"]), int(source_identity["inode"]))
            )
            _provider_cache.claim_path_no_replace(
                target,
                backup,
                expected_source_identity=expected,
            )
        claim["state"] = "moved"
        self._journal_state("skill-commit-started" if self.committed_skills else "backup-moved", backup_claims=claims)
        return True

    def commit_providers(self) -> dict[str, Any]:
        self._journal_state("backup-root-intent", backup_root_path=str(self.backup_root))
        self.backup_root.mkdir()
        backup_root_identity = list(_path_identity(self.backup_root))
        self._journal_state(
            "backup-root-ready",
            backup_root_identity=backup_root_identity,
            backup_directory_identities={".": backup_root_identity},
            backup_claims=[],
        )
        # Prove every collision belongs to the still-active runtime before its
        # manifest is moved into the transaction backup.  Keep a tree identity
        # and re-check immediately before each payload is replaced so the
        # manifest move cannot turn ownership checking into a PATH fallback or
        # leave a replacement race unobserved.
        replaceable_identities: dict[str, dict[str, Any] | None] = {}
        for staged in self.staged:
            target = _provider_target(self.managed_root, staged.spec)
            _assert_replaceable_provider_target(self.target_root, staged.spec.provider_id, target)
            replaceable_identities[staged.spec.provider_id] = _tree_identity(target) if _lexists(target) else None
        # Collision admission is read-only. A rejection here must not treat
        # the still-active metadata as transaction-published rollback output.
        self.committed_providers = True
        runtime_path = self.managed_root / RUNTIME_MANIFEST
        receipt_path = self.managed_root / INSTALL_RECEIPT
        self.old_runtime_present = self._backup(runtime_path, Path("metadata") / RUNTIME_MANIFEST)
        self.old_receipt_present = self._backup(receipt_path, Path("metadata") / INSTALL_RECEIPT)
        metadata_root = self.managed_root / "metadata"
        self.old_metadata_present = self._backup(metadata_root, Path("metadata-directory"))
        metadata_stage = self.transaction_root / "identity-metadata"
        metadata_stage.mkdir()
        frozen_contracts = (
            (CATALOG_PATH.name, self.catalog),
            (LOCK_PATH.name, self.lock),
            (COMPATIBILITY_PATH.name, self.compatibility),
        )
        for filename, value in frozen_contracts:
            (metadata_stage / filename).write_text(
                json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        metadata_cleanup_identity = _tree_cleanup_identity(metadata_stage)
        self._journal_state(
            "metadata-candidate-ready",
            metadata_target_cleanup_identity=metadata_cleanup_identity,
        )
        try:
            _provider_cache.claim_path_no_replace(
                metadata_stage,
                metadata_root,
                expected_source_identity=tuple(metadata_cleanup_identity["root_identity"]),
            )
        except (OSError, _provider_cache.CacheError) as exc:
            raise ProviderError(f"identity metadata atomic publication failed: {exc}") from exc
        if _tree_cleanup_identity(metadata_root) != metadata_cleanup_identity:
            raise ProviderError("identity metadata changed during publication")
        runtime_rows: list[dict[str, Any]] = []
        catalog_digest = _canonical_digest(self.catalog)
        lock_digest = _canonical_digest(self.lock)
        compatibility_digest = _canonical_digest(self.compatibility)
        final_interpreters: dict[str, Path | None] = {}
        for staged in self.staged:
            target = _provider_target(self.managed_root, staged.spec)
            relative_backup = _provider_backup_relative(staged.spec)
            target.parent.mkdir(parents=True, exist_ok=True)
            expected_identity = replaceable_identities[staged.spec.provider_id]
            if (_tree_identity(target) if _lexists(target) else None) != expected_identity:
                raise ProviderError(f"existing Provider target changed after ownership validation: {staged.spec.provider_id}")
            self._backup(target, relative_backup)
            self.provider_targets[staged.spec.provider_id] = target
            executable_relative = staged.executable.relative_to(staged.payload_root)
            executable = target / executable_relative
            staged_executable = staged.payload_root / executable_relative
            interpreter = staged.interpreter
            staged_interpreter = interpreter
            if interpreter is not None:
                try:
                    interpreter_relative = interpreter.relative_to(staged.payload_root)
                    staged_interpreter = staged.payload_root / interpreter_relative
                    interpreter = target / interpreter_relative
                except ValueError:
                    # Node and an explicitly selected host interpreter remain
                    # absolute host prerequisites.  Environment interpreters
                    # inside the staged payload must follow the atomic move.
                    interpreter = interpreter.resolve(strict=True)
                    staged_interpreter = interpreter
            interpreter_sha256 = (
                _file_sha256(staged_interpreter)
                if staged_interpreter and staged_interpreter.is_file()
                else ""
            )
            final_interpreters[staged.spec.provider_id] = interpreter
            provider_source_revision = (
                staged.spec.lock.get("git_commit")
                or staged.spec.lock.get("artifact_sha256_or_registry_integrity")
            )
            staged_detail = staged.receipt.get("detail") if isinstance(staged.receipt.get("detail"), dict) else {}
            library_relative = str(staged_detail.get("library_entry") or "")
            staged_library_entry = staged.payload_root / library_relative if library_relative else None
            library_entry = target / library_relative if library_relative else None
            library_entry_sha256 = (
                _file_sha256(staged_library_entry)
                if staged_library_entry and staged_library_entry.is_file()
                else ""
            )
            if library_relative and library_entry_sha256 != staged_detail.get("library_entry_sha256"):
                raise ProviderError(f"{staged.spec.provider_id}: managed library entry identity changed during commit")
            library_interpreter_relative = str(staged_detail.get("library_interpreter") or "")
            staged_library_interpreter = (
                staged.payload_root / library_interpreter_relative
                if library_interpreter_relative
                else None
            )
            library_interpreter = target / library_interpreter_relative if library_interpreter_relative else None
            library_interpreter_sha256 = (
                _file_sha256(staged_library_interpreter)
                if staged_library_interpreter and staged_library_interpreter.is_file()
                else ""
            )
            if (
                library_interpreter_relative
                and library_interpreter_sha256 != staged_detail.get("library_interpreter_sha256")
            ):
                raise ProviderError(
                    f"{staged.spec.provider_id}: managed library interpreter identity changed during commit"
                )
            platform_identities: dict[str, str] = {}
            for identity_name in (
                "platform_package_manifest",
                "platform_launcher",
                "platform_cli_entry",
                "platform_kernel",
            ):
                relative_value = str(staged_detail.get(identity_name) or "")
                if not relative_value:
                    continue
                staged_identity_path = _assert_within(
                    staged.payload_root / relative_value,
                    staged.payload_root,
                    f"staged {identity_name} identity",
                )
                identity_path = _assert_within(target / relative_value, target, f"{identity_name} identity")
                identity_digest = (
                    _file_sha256(staged_identity_path)
                    if staged_identity_path.is_file() and not _is_indirect(staged_identity_path)
                    else ""
                )
                if identity_digest != staged_detail.get(f"{identity_name}_sha256"):
                    raise ProviderError(
                        f"{staged.spec.provider_id}: managed {identity_name} changed during commit"
                    )
                platform_identities[identity_name] = str(identity_path)
                platform_identities[f"{identity_name}_sha256"] = identity_digest
            if staged.spec.provider_id == "codegraph":
                platform_identities.update(
                    {
                        "platform_package": str(staged_detail.get("platform_package") or ""),
                        "platform_package_integrity": str(staged_detail.get("platform_package_integrity") or ""),
                    }
                )
            installed_receipt = {
                **staged.receipt,
                "installation_id": self.transaction_id,
                "catalog_digest": catalog_digest,
                "lock_digest": lock_digest,
                "payload_root": str(target),
                "executable": str(executable),
                "executable_sha256": _file_sha256(staged_executable),
                "interpreter": str(interpreter) if interpreter else "",
                "interpreter_sha256": interpreter_sha256,
                "provider_source_revision": provider_source_revision,
                "adapter_version": staged.spec.adapter_version,
                "library_entry": str(library_entry) if library_entry else "",
                "library_entry_sha256": library_entry_sha256,
                "library_interpreter": str(library_interpreter) if library_interpreter else "",
                "library_interpreter_sha256": library_interpreter_sha256,
                **platform_identities,
                "installed_at": _utc_now(),
                "status": "healthy",
            }
            staged_provider_receipt = staged.payload_root / ".wuyong-provider-receipt.json"
            provider_receipt = target / staged_provider_receipt.name
            current_marker = _load_json(
                self.transaction_root / TRANSACTION_MARKER,
                "Provider transaction journal",
            )
            claims = current_marker.get("provider_claims")
            if not isinstance(claims, list):
                raise ProviderError("Provider transaction Provider claims are missing before publication")
            updated_claims: list[dict[str, Any]] = []
            matched = False
            for claim in claims:
                if not isinstance(claim, dict):
                    raise ProviderError("Provider transaction Provider claim is malformed")
                updated = dict(claim)
                if updated.get("provider_id") == staged.spec.provider_id:
                    prior_target_cleanup = updated.get("target_cleanup_identity")
                    prior_stage_cleanup = updated.get("stage_cleanup_identity")
                    if (
                        not isinstance(prior_target_cleanup, dict)
                        or not isinstance(prior_stage_cleanup, dict)
                        or _tree_cleanup_identity(staged.payload_root) != prior_target_cleanup
                        or _tree_cleanup_identity(staged.payload_root.parent) != prior_stage_cleanup
                    ):
                        raise ProviderError(
                            f"{staged.spec.provider_id}: staged Provider changed before receipt publication"
                        )
                    receipt_identity = _write_json_atomic_new(
                        staged_provider_receipt,
                        installed_receipt,
                    )
                    staged_cleanup_identity = _cleanup_identity_with_file(
                        prior_target_cleanup,
                        staged_provider_receipt.name,
                        file_identity=receipt_identity,
                    )
                    if _tree_cleanup_identity(staged.payload_root) != staged_cleanup_identity:
                        raise ProviderError(
                            f"{staged.spec.provider_id}: staged Provider receipt publication changed an unknown object"
                        )
                    updated["target_cleanup_identity"] = staged_cleanup_identity
                    updated["stage_cleanup_identity"] = _cleanup_identity_without_subtree(
                        prior_stage_cleanup,
                        "payload",
                    )
                    updated["payload_identity"] = _provider_payload_identity(staged.payload_root)
                    updated["target_directory_identity"] = list(staged_cleanup_identity["root_identity"])
                    matched = True
                updated_claims.append(updated)
            if not matched:
                raise ProviderError(f"{staged.spec.provider_id}: Provider claim is missing before publication")
            retained_stage_cleanup_identity = _cleanup_identity_with_file(
                prior_stage_cleanup,
                "payload/" + staged_provider_receipt.name,
                file_identity=receipt_identity,
            )
            self._journal_state("provider-ready-to-move", provider_claims=updated_claims)
            try:
                _provider_cache.claim_path_no_replace(
                    staged.payload_root,
                    target,
                    expected_source_identity=tuple(staged_cleanup_identity["root_identity"]),
                )
            except (OSError, _provider_cache.CacheError) as exc:
                # The move-ready journal describes the stage after publication.
                # If publication never happened, retain the original known stage
                # plus our identity-bound receipt for the ordinary rollback.
                if (
                    not _lexists(target)
                    and _lexists(staged.payload_root)
                    and _tree_cleanup_identity(staged.payload_root.parent) == retained_stage_cleanup_identity
                ):
                    for claim in updated_claims:
                        if claim.get("provider_id") == staged.spec.provider_id:
                            claim["stage_cleanup_identity"] = retained_stage_cleanup_identity
                    self._journal_state("provider-ready-to-move", provider_claims=updated_claims)
                raise ProviderError(f"{staged.spec.provider_id}: Provider target atomic publication failed: {exc}") from exc
            if _tree_cleanup_identity(target) != staged_cleanup_identity:
                raise ProviderError(f"{staged.spec.provider_id}: Provider target changed during publication")
            self._journal_state("provider-moved-before-receipt", provider_claims=updated_claims)
            self._test_pause("provider-moved-before-receipt")
            runtime_rows.append({
                "id": staged.spec.provider_id,
                "active_version": staged.spec.version,
                "runtime_root": str(target),
                "executable": str(executable),
                "executable_sha256": installed_receipt["executable_sha256"],
                "interpreter": str(interpreter) if interpreter else "",
                "interpreter_sha256": interpreter_sha256,
                "provider_source_revision": provider_source_revision,
                "adapter_version": staged.spec.adapter_version,
                "library_entry": str(library_entry) if library_entry else "",
                "library_entry_sha256": library_entry_sha256,
                "library_interpreter": str(library_interpreter) if library_interpreter else "",
                "library_interpreter_sha256": library_interpreter_sha256,
                **platform_identities,
                "install_receipt": str(provider_receipt),
                "health_status": "healthy",
                "installed_at": _utc_now(),
            })
        runtime = {
            "schema_version": "wuyong-provider-runtime/v1",
            "installation_id": self.transaction_id,
            "catalog_digest": catalog_digest,
            "lock_digest": lock_digest,
            "compatibility_digest": compatibility_digest,
            "identity_metadata": {
                "catalog": str(metadata_root / CATALOG_PATH.name),
                "lock": str(metadata_root / LOCK_PATH.name),
                "compatibility": str(metadata_root / COMPATIBILITY_PATH.name),
            },
            "providers": runtime_rows,
        }
        runtime_candidate = self.transaction_root / "runtime-candidate.json"
        _write_json_atomic_new(runtime_candidate, runtime)
        runtime_candidate_digest, runtime_candidate_bytes = _file_sha256_size(runtime_candidate)
        runtime_candidate_metadata = runtime_candidate.lstat()
        runtime_identity = {
            "bytes": runtime_candidate_bytes,
            "sha256": runtime_candidate_digest,
            "device": int(runtime_candidate_metadata.st_dev),
            "inode": int(runtime_candidate_metadata.st_ino),
        }
        self._journal_state("runtime-candidate-ready", runtime_target_identity=runtime_identity)
        self._test_pause("runtime-write-ready")
        try:
            _provider_cache.claim_path_no_replace(
                runtime_candidate,
                runtime_path,
                expected_source_identity=(runtime_identity["device"], runtime_identity["inode"]),
            )
        except (OSError, _provider_cache.CacheError) as exc:
            raise ProviderError(f"runtime manifest atomic publication failed: {exc}") from exc
        published_runtime_metadata = runtime_path.lstat()
        if (
            _file_sha256(runtime_path) != runtime_identity["sha256"]
            or runtime_path.stat().st_size != runtime_identity["bytes"]
            or (int(published_runtime_metadata.st_dev), int(published_runtime_metadata.st_ino))
            != (runtime_identity["device"], runtime_identity["inode"])
        ):
            raise ProviderError("runtime manifest changed during publication")
        self._journal_state("runtime-write-ready", runtime_target_identity=runtime_identity)
        for staged in self.staged:
            target = self.provider_targets[staged.spec.provider_id]
            installed = StagedProvider(
                staged.spec,
                target,
                target / staged.executable.relative_to(staged.payload_root),
                final_interpreters[staged.spec.provider_id],
                staged.receipt,
            )
            post_verify_root = self.transaction_root / "post-commit-verification"
            marker = _load_json(self.transaction_root / TRANSACTION_MARKER, "Provider transaction marker")
            baseline = marker.get("post_commit_cleanup_identity")
            if not isinstance(baseline, dict):
                raise ProviderError("Provider post-commit verification state has no durable identity")
            _validate_cleanup_manifest(baseline, "post-commit verification baseline")
            if _tree_cleanup_identity(post_verify_root) != baseline:
                raise ProviderError("Provider post-commit verification state changed before execution")
            guard = _ProviderVerificationDirectoryGuard()
            try:
                guard.pin(self.transaction_root, tuple(marker["transaction_root_identity"]))
                guard.pin(post_verify_root, tuple(baseline["root_identity"]))
                for relative in (
                    staged.spec.provider_id,
                    f"{staged.spec.provider_id}/provider-home",
                    f"{staged.spec.provider_id}/provider-temp",
                ):
                    row = _cleanup_manifest_entry(baseline, relative, "directory")
                    guard.pin(post_verify_root / relative, (row["device"], row["inode"]))
                _verify_provider(
                    installed,
                    fail_at=self.fail_at,
                    capability_fixture=False,
                    state_root=post_verify_root / staged.spec.provider_id,
                    directory_guard=guard,
                )
                guard.assert_current()
                verified_identity = _validated_post_commit_verification(
                    post_verify_root, baseline, staged.spec.provider_id,
                )
            finally:
                guard.close()
            if _tree_cleanup_identity(post_verify_root) != verified_identity:
                raise ProviderError("Provider post-commit verification state changed before registration")
            self._journal_state(
                "runtime-write-ready", post_commit_cleanup_identity=verified_identity,
            )
        self._journal_state("providers-postverified")
        return runtime

    def stage_skills(self) -> dict[str, str]:
        stage_root = self.transaction_root / "skill-stage"
        marker = _load_json(
            self.transaction_root / TRANSACTION_MARKER,
            "Provider transaction Skill staging journal",
        )
        root_identity = marker.get("skill_stage_root_identity")
        empty_cleanup = marker.get("skill_stage_cleanup_identity")
        if (
            not isinstance(root_identity, list)
            or len(root_identity) != 2
            or not isinstance(empty_cleanup, dict)
            or _path_identity(stage_root) != (int(root_identity[0]), int(root_identity[1]))
            or _tree_cleanup_identity(stage_root) != empty_cleanup
        ):
            raise ProviderError("Provider transaction Skill stage changed before staging")
        migration = _load_visible_skill_migration()
        migration_plan: list[str] = []
        for child in sorted(self.target_root.iterdir()):
            if not child.name.startswith("wuyong-") or (not child.is_dir() and not child.is_symlink()):
                continue
            action, reason = migration.classify(child)
            if action == "manual_review_required":
                raise ProviderError(f"visible Skill migration requires manual review: {child}: {reason}")
            if action == "remove":
                migration_plan.append(child.name)
        _write_json_atomic_new(
            stage_root / ".migration-plan.json",
            {"schema_version": "wuyong-visible-skill-migration-plan/v1", "remove": migration_plan},
        )
        if {child.name for child in stage_root.iterdir()} != {".migration-plan.json"}:
            raise ProviderError("Skill staging plan contains an unregistered entry")
        self._journal_state(
            "skill-plan-ready",
            skill_stage_cleanup_identity=_tree_cleanup_identity(stage_root),
        )
        kinds: dict[str, str] = {}
        for row in self.skills:
            name = row["name"]
            if self.fail_at == f"skill:{name}":
                raise ProviderError(f"injected Skill stage failure: {name}")
            source = ROOT / row["path"]
            candidate = stage_root / name
            kind = "copy-transaction"
            if self.install_mode == "link":
                try:
                    os.symlink(source, candidate, target_is_directory=True)
                    kind = "symlink-transaction"
                except OSError:
                    _copy_skill(source, candidate)
                    kind = "copy-fallback-transaction"
            else:
                _copy_skill(source, candidate)
            if not (candidate / "SKILL.md").is_file() or not (candidate / "skill.capability.json").is_file():
                raise ProviderError(f"staged Skill identity is incomplete: {name}")
            kinds[name] = kind
            completed_names = set(kinds)
            expected_so_far = {".migration-plan.json", *completed_names}
            if {child.name for child in stage_root.iterdir()} != expected_so_far:
                raise ProviderError("Skill staging produced an unregistered entry")
            partial_claims: list[dict[str, Any]] = []
            for completed in self.skills:
                completed_name = completed["name"]
                if completed_name not in completed_names:
                    continue
                completed_candidate = stage_root / completed_name
                if not _staged_skill_is_exact(
                    ROOT / completed["path"],
                    completed_candidate,
                    kinds[completed_name],
                ):
                    raise ProviderError(
                        f"staged Skill payload is not an exact repository projection: {completed_name}"
                    )
                partial_claim: dict[str, Any] = {
                    "name": completed_name,
                    "target": str(self.target_root / completed_name),
                    "kind": kinds[completed_name],
                }
                if completed_candidate.is_symlink():
                    metadata = completed_candidate.lstat()
                    partial_claim.update({
                        "link_source": str(completed_candidate.resolve(strict=True)),
                        "device": int(metadata.st_dev),
                        "inode": int(metadata.st_ino),
                    })
                else:
                    partial_claim["cleanup_identity"] = _tree_cleanup_identity(completed_candidate)
                partial_claims.append(partial_claim)
            self._journal_state(
                "skill-stage-progress",
                skill_stage_cleanup_identity=_tree_cleanup_identity(stage_root),
                skill_stage_kinds=dict(kinds),
                skill_claims=partial_claims,
            )
        expected_children = {".migration-plan.json", *[row["name"] for row in self.skills]}
        if {child.name for child in stage_root.iterdir()} != expected_children:
            raise ProviderError("Skill staging produced an unregistered entry")
        for row in self.skills:
            if not _staged_skill_is_exact(ROOT / row["path"], stage_root / row["name"], kinds[row["name"]]):
                raise ProviderError(f"staged Skill payload is not an exact repository projection: {row['name']}")
        skill_claims: list[dict[str, Any]] = []
        for row in self.skills:
            candidate = stage_root / row["name"]
            claim: dict[str, Any] = {
                "name": row["name"],
                "target": str(self.target_root / row["name"]),
                "kind": kinds[row["name"]],
            }
            if candidate.is_symlink():
                metadata = candidate.lstat()
                claim.update({
                    "link_source": str(candidate.resolve(strict=True)),
                    "device": int(metadata.st_dev),
                    "inode": int(metadata.st_ino),
                })
            else:
                claim["cleanup_identity"] = _tree_cleanup_identity(candidate)
            skill_claims.append(claim)
        self._journal_state(
            "skill-staged",
            skill_stage_cleanup_identity=_tree_cleanup_identity(stage_root),
            skill_stage_kinds=dict(kinds),
            skill_claims=skill_claims,
        )
        return kinds

    def commit_skills(self) -> None:
        stage_root = self.transaction_root / "skill-stage"
        self.committed_skills = True
        migration_plan = _load_json(stage_root / ".migration-plan.json", "visible Skill migration plan")
        for name in migration_plan.get("remove", []):
            if not isinstance(name, str) or not name.startswith("wuyong-") or Path(name).name != name:
                raise ProviderError("visible Skill migration plan contains an unsafe name")
            target = self.target_root / name
            if _lexists(target):
                self._backup(target, Path("skills-migrated") / name, allow_indirect=True)
                self.migrated_skill_targets[name] = target
        for row in self.skills:
            name = row["name"]
            target = self.target_root / name
            if _lexists(target) and _is_indirect(target):
                resolved = target.resolve(strict=False)
                source = (ROOT / row["path"]).resolve(strict=True)
                if resolved != source:
                    raise ProviderError(f"refusing to replace unmanaged Skill link: {target}")
            self._backup(target, Path("skills") / name, allow_indirect=True)
            # Record the target only after its old state has been moved into
            # this transaction, but before claiming the staged replacement.
            # A later os.replace failure must restore this in-flight target;
            # untouched later Skills must never enter rollback at all.
            self.skill_targets[name] = target
            candidate = stage_root / name
            claim = next(
                row
                for row in _load_json(
                    self.transaction_root / TRANSACTION_MARKER,
                    "Provider Skill commit journal",
                ).get("skill_claims") or []
                if isinstance(row, dict) and row.get("name") == name
            )
            # Backup records use their own states. Restore the existing Skill
            # commit phase before publication so a move-before-next-journal
            # interruption retains a durable recovery boundary.
            self._journal_state("skill-commit-started")
            if candidate.is_symlink():
                _provider_cache.claim_symlink_no_replace(
                    candidate,
                    target,
                    expected_source_identity=(int(claim["device"]), int(claim["inode"])),
                )
            else:
                cleanup_identity = claim.get("cleanup_identity")
                if not isinstance(cleanup_identity, dict):
                    raise ProviderError(f"Skill commit has no durable source identity: {name}")
                root_identity = cleanup_identity.get("root_identity")
                if not isinstance(root_identity, list) or len(root_identity) != 2:
                    raise ProviderError(f"Skill commit source identity is malformed: {name}")
                _provider_cache.claim_path_no_replace(
                    candidate,
                    target,
                    expected_source_identity=(int(root_identity[0]), int(root_identity[1])),
                )

    def cross_verify(self) -> dict[str, Any]:
        if self.fail_at == "cross":
            raise ProviderError("injected cross verification failure")
        runtime = _load_json(self.managed_root / RUNTIME_MANIFEST, "installed Provider runtime")
        rows = runtime.get("providers")
        runtime_ids = [str(row.get("id") or "") for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
        if (
            not isinstance(rows, list)
            or len(runtime_ids) != len(rows)
            or runtime_ids != list(PROVIDER_IDS)
            or len(set(runtime_ids)) != len(runtime_ids)
        ):
            raise ProviderError("installed Provider runtime does not contain exactly the required Provider group")
        for row in rows:
            runtime_root = Path(str(row.get("runtime_root") or ""))
            executable = Path(str(row.get("executable") or ""))
            receipt = Path(str(row.get("install_receipt") or ""))
            _assert_within(runtime_root, self.managed_root, "Provider runtime")
            _assert_within(executable, runtime_root, "Provider executable")
            _assert_within(receipt, runtime_root, "Provider receipt")
            if (
                _is_indirect(runtime_root)
                or not runtime_root.is_dir()
                or _is_indirect(executable)
                or not executable.is_file()
                or _is_indirect(receipt)
                or not receipt.is_file()
            ):
                raise ProviderError(f"installed Provider runtime is incomplete: {row.get('id')}")
        installed_names = {row["name"] for row in self.skills}
        if len(installed_names) != len(self.skills) or "wuyong-code-review" not in installed_names:
            raise ProviderError(
                "public Skill set must match the canonical version registry without duplicates "
                f"and include wuyong-code-review: {sorted(installed_names)}"
            )
        forbidden = {"wuyong-graphify", "wuyong-codegraph", "wuyong-code-review-graph", "wuyong-archify", "wuyong-xerj", "wuyong-moli"}
        if installed_names & forbidden:
            raise ProviderError("Provider brands leaked into the public Skill Registry")
        for name in installed_names:
            target = self.target_root / name
            if not (target / "SKILL.md").is_file() or not (target / "skill.capability.json").is_file():
                raise ProviderError(f"installed Skill identity is incomplete: {name}")
        if any(_lexists(path) for path in self.migrated_skill_targets.values()):
            raise ProviderError("retired/internalized visible Skill migration did not commit")
        required_links = (
            self.target_root / "wuyong-task-wizard" / "internal-runtime" / "provider-hub" / "adapters" / "archify_adapter.py",
            self.target_root / "wuyong-code-map" / "scripts" / "provider_candidate_adapter.py",
            self.target_root / "wuyong-code-review" / "scripts" / "review_run.py",
        )
        missing = [str(path) for path in required_links if not path.is_file()]
        if missing:
            raise ProviderError("installed cross-component Provider adapters are missing: " + ", ".join(missing))
        provider_cli = self.target_root / "wuyong-task-wizard" / "scripts" / "provider_cli.py"
        installed_skill_identities = {
            name: _tree_cleanup_identity(self.target_root / name)
            for name in installed_names
        }
        cross_environment = dict(os.environ)
        cross_environment["PYTHONDONTWRITEBYTECODE"] = "1"
        cross_environment["PYTHONUTF8"] = "1"
        cross_commands = [["list"], ["doctor"], *[["resolve", provider_id] for provider_id in PROVIDER_IDS]]
        command_results: list[dict[str, Any]] = []
        runtime_by_id = {str(row["id"]): row for row in rows}
        for arguments in cross_commands:
            checked = _run_bounded(
                [
                    Path(sys.executable).resolve(strict=True),
                    "-B",
                    provider_cli,
                    "--install-root",
                    self.target_root,
                    *arguments,
                ],
                cwd=self.target_root,
                timeout=DEFAULT_TIMEOUT_SECONDS,
                env=cross_environment,
            )
            changed_skills = [
                name
                for name, expected in installed_skill_identities.items()
                if _tree_cleanup_identity(self.target_root / name) != expected
            ]
            if changed_skills:
                raise ProviderError(
                    "installed Wizard Provider cross-check changed installed Skill trees: "
                    + ", ".join(sorted(changed_skills))
                )
            if checked.returncode != 0 or checked.timed_out or checked.truncated or checked.background_processes_started:
                detail = ""
                if arguments == ["doctor"] and checked.stdout and not checked.truncated:
                    try:
                        failed_payload = json.loads(checked.stdout)
                    except (TypeError, json.JSONDecodeError):
                        failed_payload = None
                    checks = failed_payload.get("checks") if isinstance(failed_payload, dict) else None
                    first_failed = next(
                        (
                            row
                            for row in checks or []
                            if isinstance(row, dict) and row.get("status") != "pass"
                        ),
                        None,
                    )
                    if isinstance(first_failed, dict):
                        failed_receipt = first_failed.get("receipt")
                        receipt_diagnostic = {
                            name: failed_receipt[name]
                            for name in ("status", "exit_code", "timed_out", "truncated", "warnings")
                            if name in failed_receipt
                        } if isinstance(failed_receipt, dict) else {}
                        detail = _bounded_verification_diagnostic(
                            json.dumps(
                                {
                                    "provider_id": first_failed.get("provider_id"),
                                    "detail": first_failed.get("detail"),
                                    "health": first_failed.get("health"),
                                    "receipt": receipt_diagnostic,
                                },
                                ensure_ascii=False,
                                sort_keys=True,
                            )
                        )
                if not detail:
                    detail = _bounded_verification_diagnostic(
                        (checked.stderr or checked.stdout).strip()
                    )
                raise ProviderError(
                    f"installed Wizard Provider cross-check failed: {' '.join(arguments)}: "
                    f"exit={checked.returncode}; timed_out={checked.timed_out}; "
                    f"truncated={checked.truncated}; background={checked.background_processes_started}; "
                    f"detail={detail}"
                )
            try:
                parsed = json.loads(checked.stdout)
            except (TypeError, json.JSONDecodeError) as exc:
                raise ProviderError(
                    f"installed Wizard Provider cross-check returned malformed JSON: {' '.join(arguments)}"
                ) from exc
            validated_result: dict[str, Any]
            if arguments == ["list"]:
                listed = parsed.get("providers") if isinstance(parsed, dict) else None
                listed_ids = [str(row.get("id") or "") for row in listed if isinstance(row, dict)] if isinstance(listed, list) else []
                if (
                    parsed.get("status") != "pass"
                    or parsed.get("installation_id") != self.transaction_id
                    or listed_ids != list(PROVIDER_IDS)
                    or len(listed_ids) != len(listed)
                    or len(set(listed_ids)) != len(listed_ids)
                    or any(
                        observed.get("version") != runtime_by_id[provider_id].get("active_version")
                        or observed.get("source_revision")
                        != runtime_by_id[provider_id].get("provider_source_revision")
                        or observed.get("health_status") != "healthy"
                        for provider_id, observed in zip(PROVIDER_IDS, listed)
                    )
                ):
                    raise ProviderError("installed Wizard Provider list result identity is inconsistent")
                validated_result = {
                    "status": "pass",
                    "installation_id": self.transaction_id,
                    "provider_ids": list(PROVIDER_IDS),
                }
            elif arguments == ["doctor"]:
                checks = parsed.get("checks") if isinstance(parsed, dict) else None
                check_ids = [str(row.get("provider_id") or "") for row in checks if isinstance(row, dict)] if isinstance(checks, list) else []
                if (
                    parsed.get("status") != "pass"
                    or check_ids != list(PROVIDER_IDS)
                    or len(check_ids) != len(checks)
                    or len(set(check_ids)) != len(check_ids)
                    or any(
                        row.get("status") != "pass"
                        or row.get("resolution") != "managed"
                        or not isinstance(row.get("health"), dict)
                        or row["health"].get("status") != "healthy"
                        for row in checks
                    )
                ):
                    raise ProviderError("installed Wizard Provider doctor result identity is inconsistent")
                validated_result = {"status": "pass", "provider_ids": list(PROVIDER_IDS)}
            else:
                provider_id = arguments[1]
                resolved = parsed.get("provider") if isinstance(parsed, dict) else None
                runtime_row = runtime_by_id[provider_id]
                if not isinstance(resolved, dict):
                    raise ProviderError(f"installed Wizard Provider resolve result is malformed: {provider_id}")
                resolved_root = Path(str(resolved.get("runtime_root") or ""))
                resolved_executable = Path(str(resolved.get("executable") or ""))
                resolved_receipt = Path(str(resolved.get("install_receipt") or ""))
                if (
                    parsed.get("status") != "pass"
                    or resolved.get("id") != provider_id
                    or resolved.get("resolution") != "managed"
                    or str(resolved_root) != str(runtime_row.get("runtime_root") or "")
                    or str(resolved_executable) != str(runtime_row.get("executable") or "")
                    or str(resolved_receipt) != str(runtime_row.get("install_receipt") or "")
                ):
                    raise ProviderError(f"installed Wizard Provider resolve result identity is inconsistent: {provider_id}")
                if provider_id == "archify":
                    canonical_archify = self.managed_root / "archify"
                    if (
                        Path(os.path.abspath(resolved_root)) != Path(os.path.abspath(canonical_archify))
                        or resolved_root.resolve(strict=True) != canonical_archify.resolve(strict=True)
                    ):
                        raise ProviderError("installed Wizard Provider resolve did not bind the canonical Archify path")
                _assert_within(resolved_root, self.managed_root, "resolved Provider runtime")
                _assert_within(resolved_executable, resolved_root, "resolved Provider executable")
                _assert_within(resolved_receipt, resolved_root, "resolved Provider receipt")
                validated_result = {
                    "status": "pass",
                    "provider_id": provider_id,
                    "runtime_root": str(resolved_root),
                    "executable": str(resolved_executable),
                    "install_receipt": str(resolved_receipt),
                }
            command_results.append(
                {
                    "command": " ".join(arguments),
                    "exit_code": checked.returncode,
                    "timed_out": checked.timed_out,
                    "truncated": checked.truncated,
                    "background_processes_started": checked.background_processes_started,
                    "validated_result": validated_result,
                }
            )
        return {
            "status": "pass",
            "provider_ids": list(PROVIDER_IDS),
            "public_skill_count": len(installed_names),
            "provider_brands_public": False,
            "old_archify_path_compatible": any(
                row.get("command") == "resolve archify"
                and row.get("validated_result", {}).get("status") == "pass"
                and row.get("validated_result", {}).get("provider_id") == "archify"
                and Path(str(row.get("validated_result", {}).get("runtime_root") or ""))
                == self.managed_root / "archify"
                for row in command_results
            ),
            "provider_cli_checks": command_results,
        }

    def finish(self, runtime: dict[str, Any], cross: dict[str, Any], skill_kinds: dict[str, str]) -> dict[str, Any]:
        previous_snapshot = (
            "retained-one-generation" if self._promote_previous_snapshot() else "unavailable-first-install"
        )
        self._test_pause("previous-snapshot-promoted")
        self.validate_pending()
        pending_legacy = list(self._pending_install_rollbacks)
        receipt = {
            "schema_version": "wuyong-provider-install-receipt/v1",
            "installation_id": self.transaction_id,
            "status": "success",
            "provider_group": PROVIDER_GROUP,
            "provider_install_order": list(PROVIDER_IDS),
            "skill_install_started_after_provider_commit": True,
            "providers": runtime["providers"],
            "legacy_providers": self.legacy_report,
            "offline_cache": self.cache_report,
            "windows_path_budget": self.path_budget_report,
            "skills": [{**row, "install_kind": skill_kinds[row["name"]]} for row in self.skills],
            "migrated_visible_skills": sorted(self.migrated_skill_targets),
            "cross_verification": cross,
            "global_side_effects": [],
            "previous_installation_snapshot": previous_snapshot,
            "legacy_provider_finalization": {
                "status": "committed-at-receipt-publication",
                "providers": pending_legacy,
                "marker_cleanup": "best-effort-after-commit",
            },
            "transaction_payload_identity": _load_json(
                self.transaction_root / TRANSACTION_MARKER,
                "Provider transaction commit journal",
            ).get("transaction_payload_identity"),
            # The immutable commit receipt names the append-only cleanup
            # records up front.  Cleanup never rewrites this commit proof.
            "transaction_cleanup": _expected_transaction_cleanup_receipt(
                self.managed_root,
                self.transaction_id,
            ),
            "completed_at": _utc_now(),
        }
        receipt_target = self.managed_root / INSTALL_RECEIPT
        receipt_candidate = self.transaction_root / "receipt-candidate.json"
        _write_json_atomic_new(receipt_candidate, receipt)
        receipt_digest, receipt_bytes = _file_sha256_size(receipt_candidate)
        receipt_metadata = receipt_candidate.lstat()
        receipt_identity = {
            "bytes": receipt_bytes,
            "sha256": receipt_digest,
            "device": int(receipt_metadata.st_dev),
            "inode": int(receipt_metadata.st_ino),
        }
        self._journal_state("receipt-candidate-ready", receipt_target_identity=receipt_identity)
        try:
            _provider_cache.claim_path_no_replace(
                receipt_candidate,
                receipt_target,
                expected_source_identity=(receipt_identity["device"], receipt_identity["inode"]),
            )
        except (OSError, _provider_cache.CacheError) as exc:
            raise ProviderError(f"final install receipt atomic publication failed: {exc}") from exc
        published_receipt_metadata = receipt_target.lstat()
        if (
            receipt_target.stat().st_size != receipt_identity["bytes"]
            or _file_sha256(receipt_target) != receipt_identity["sha256"]
            or (int(published_receipt_metadata.st_dev), int(published_receipt_metadata.st_ino))
            != (receipt_identity["device"], receipt_identity["inode"])
        ):
            raise ProviderError("final install receipt changed during publication")
        # Publishing the complete final receipt is the commit point.  Before
        # it, every Provider, Skill and legacy target remains rollbackable.
        # Marker/transaction cleanup after it is diagnostic and must not turn
        # a consistent committed installation into a false rollback claim.
        self._committed = True
        try:
            self._journal_state(
                "receipt-published",
                transaction_payload_identity=receipt["transaction_payload_identity"],
                receipt_target_identity=receipt_identity,
            )
        except Exception as exc:
            receipt["commit_journal_warning"] = str(exc)
        self._test_pause("receipt-published")
        receipt["legacy_marker_cleanup"] = self._release_legacy_claims(validated=True)
        self._test_pause("legacy-marker-released")
        receipt["transaction_cleanup"] = self._cleanup_success()
        return receipt

    def _cleanup_success(self) -> dict[str, Any]:
        warnings: list[str] = []
        lock = self.managed_root / INSTALL_LOCK
        released = self.transaction_root / "released-install-lock"
        lock_released = False
        if not _lexists(lock):
            try:
                _released_lock_owner(
                    released,
                    transaction_id=self.transaction_id,
                    lock_nonce=self._lock_nonce,
                    transaction_root=self.transaction_root,
                )
                lock_released = True
            except ProviderError as exc:
                warnings.append(f"transaction lock cleanup deferred: {exc}")
        if _lexists(lock) and (_is_indirect(lock) or not lock.is_dir()):
            warnings.append("transaction lock cleanup deferred: lock is indirect or has the wrong type")
        elif _lexists(lock):
            try:
                owner = lock / TRANSACTION_OWNER
                if not owner.is_file() or _is_indirect(owner):
                    raise ProviderError("Provider transaction lock owner is missing or indirect")
                payload = _load_json(owner, "Provider transaction owner journal")
                if (
                    payload.get("transaction_id") != self.transaction_id
                    or payload.get("lock_nonce") != self._lock_nonce
                    or Path(os.path.abspath(str(payload.get("transaction_root") or "")))
                    != Path(os.path.abspath(self.transaction_root))
                ):
                    raise ProviderError("Provider transaction lock ownership changed before cleanup")
                if {child.name for child in lock.iterdir()} != {TRANSACTION_OWNER}:
                    raise ProviderError("Provider transaction lock contains unknown entries")
                marker = _load_json(
                    self.transaction_root / TRANSACTION_MARKER,
                    "Provider transaction cleanup journal",
                )
                _release_install_lock_exact(lock, released, marker)
                lock_released = True
                self._test_pause("lock-released")
            except (OSError, ProviderError) as exc:
                warnings.append(f"transaction lock cleanup deferred: {exc}")
        if lock_released and _lexists(self.transaction_root) and (
            _is_indirect(self.transaction_root) or not self.transaction_root.is_dir()
        ):
            warnings.append("transaction directory cleanup deferred: root is indirect or has the wrong type")
        elif lock_released and _lexists(self.transaction_root):
            try:
                allowed = {
                    TRANSACTION_MARKER,
                    TRANSACTION_JOURNAL_SECONDARY,
                    "backup",
                    "cache-view",
                    "cache-view-stage",
                    "failed-new",
                    "failure-receipt.json",
                    "legacy-receipt-candidate.json",
                    "identity-metadata",
                    "legacy-stage",
                    "post-commit-verification",
                    "previous-install-candidate",
                    "retained-current-snapshot",
                    "retained-restore-stage",
                    "released-install-lock",
                    "s",
                    "skill-stage",
                }
                unknown = {child.name for child in self.transaction_root.iterdir()} - allowed
                if unknown:
                    raise ProviderError(
                        "transaction cleanup contains unknown entries; preserved: "
                        + ", ".join(sorted(unknown))
                    )
                marker = _load_json(self.transaction_root / TRANSACTION_MARKER, "Provider transaction cleanup journal")
                if marker.get("transaction_id") != self.transaction_id or marker.get("lock_nonce") != self._lock_nonce:
                    raise ProviderError("transaction cleanup journal identity changed; preserved")
                _remove_transaction_tree_exact(self.transaction_root, marker, self.lock)
            except (OSError, ProviderError) as exc:
                warnings.append(f"transaction directory cleanup deferred: {exc}")
        _cleanup_root, cleanup_intent, cleanup_completed = _transaction_cleanup_paths(
            self.managed_root,
            self.transaction_id,
        )
        cleanup_warning = _transaction_cleanup_warning_path(self.managed_root, self.transaction_id)
        warning_published = False
        if warnings:
            if _lexists(cleanup_warning):
                warnings.append("durable cleanup warning target already exists; preserved")
            else:
                warning_payload = {
                    "schema_version": "wuyong-provider-transaction-cleanup-warning/v1",
                    "transaction_id": self.transaction_id,
                    "target_root": str(self.target_root.resolve(strict=False)),
                    "status": "deferred",
                    "warnings": list(warnings),
                    "cleanup_intent": str(cleanup_intent),
                    "cleanup_result": str(cleanup_completed),
                    "recorded_at": _utc_now(),
                }
                try:
                    _write_json_atomic_new(cleanup_warning, warning_payload)
                    warning_published = True
                except Exception as exc:
                    warnings.append(f"durable cleanup warning publication failed: {exc}")
        return {
            "status": "completed" if not warnings else "deferred",
            "warnings": warnings,
            "durable_intent": str(cleanup_intent) if _lexists(cleanup_intent) else None,
            "durable_result": str(cleanup_completed) if _lexists(cleanup_completed) else None,
            "durable_warning": str(cleanup_warning) if warning_published else None,
        }

    def _restore_backup_target(self, relative: Path, target: Path, marker: dict[str, Any]) -> bool:
        backup = self.backup_root / relative
        claims = [
            row
            for row in marker.get("backup_claims") or []
            if isinstance(row, dict) and row.get("relative") == relative.as_posix()
        ]
        if not claims:
            return False
        if len(claims) != 1 or Path(str(claims[0].get("backup") or "")) != backup:
            raise ProviderError(f"Provider backup claim is ambiguous: {relative.as_posix()}")
        row = claims[0]
        if not _lexists(backup):
            return False
        kind = row.get("kind")
        if kind == "directory":
            cleanup_identity = row.get("cleanup_identity")
            if not isinstance(cleanup_identity, dict):
                raise ProviderError(f"Provider backup directory identity is missing: {relative.as_posix()}")
            _restore_path_no_replace(
                backup,
                target,
                f"Provider backup {relative.as_posix()}",
                expected_tree=cleanup_identity,
            )
        elif kind == "file":
            _restore_path_no_replace(
                backup,
                target,
                f"Provider backup {relative.as_posix()}",
                expected_file=(
                    int(row.get("bytes", -1)),
                    str(row.get("sha256") or ""),
                    int(row.get("device", -1)),
                    int(row.get("inode", -1)),
                ),
            )
        else:
            raise ProviderError(f"Provider backup kind cannot be restored safely: {relative.as_posix()}")
        return True

    def _prevalidate_backup_target(self, relative: Path, marker: dict[str, Any]) -> None:
        """Validate one durable backup claim without modifying either path."""

        backup = self.backup_root / relative
        claims = [
            row
            for row in marker.get("backup_claims") or []
            if isinstance(row, dict) and row.get("relative") == relative.as_posix()
        ]
        if not claims:
            return
        if len(claims) != 1 or Path(str(claims[0].get("backup") or "")) != backup:
            raise ProviderError(f"Provider backup claim is ambiguous: {relative.as_posix()}")
        row = claims[0]
        if not _lexists(backup):
            return
        kind = row.get("kind")
        if kind == "directory":
            expected = row.get("cleanup_identity")
            if not isinstance(expected, dict) or _tree_cleanup_identity(backup) != expected:
                raise ProviderError(f"Provider backup directory changed: {relative.as_posix()}")
        elif kind == "file":
            if _provider_cache.regular_file_cleanup_identity(backup) != {
                key: row.get(key) for key in ("bytes", "sha256", "device", "inode")
            }:
                raise ProviderError(f"Provider backup file changed: {relative.as_posix()}")
        elif kind == "symlink":
            metadata = backup.lstat()
            if (
                not backup.is_symlink()
                or (int(metadata.st_dev), int(metadata.st_ino))
                != (int(row.get("device", -1)), int(row.get("inode", -1)))
                or os.readlink(backup) != str(row.get("link_target") or "")
            ):
                raise ProviderError(f"Provider backup link changed: {relative.as_posix()}")
        else:
            raise ProviderError(f"Provider backup kind is invalid: {relative.as_posix()}")

    def _prevalidate_rollback(self, marker: dict[str, Any]) -> None:
        """Prove every rollback input before the first target is changed."""

        for provider_id, ownership in self._pending_install_rollbacks.items():
            intent = self._pending_legacy_claim_intents.get(provider_id)
            cleanup_identity = intent.get("cleanup_identity") if isinstance(intent, dict) else None
            if (
                not isinstance(cleanup_identity, dict)
                or not _install_ownership_matches(ownership)
                or _tree_cleanup_identity(ownership.target) != cleanup_identity
            ):
                raise ProviderError(f"legacy Provider rollback identity changed: {provider_id}")

        stable_previous = self.managed_root / PREVIOUS_INSTALL
        old_previous = self.backup_root / "previous-install-generation"
        if self.previous_snapshot_promoted and _lexists(stable_previous):
            expected = marker.get("previous_snapshot_cleanup_identity")
            if not isinstance(expected, dict) or _tree_cleanup_identity(stable_previous) != expected:
                raise ProviderError("promoted previous snapshot changed before rollback")
        if self.old_previous_snapshot_present and _lexists(old_previous):
            expected = marker.get("old_previous_snapshot_cleanup_identity")
            if not isinstance(expected, dict) or _tree_cleanup_identity(old_previous) != expected:
                raise ProviderError("older previous snapshot changed before rollback")

        if self.committed_skills:
            claim_rows = marker.get("skill_claims") or []
            for name, target in self.skill_targets.items():
                claim = next(
                    (row for row in claim_rows if isinstance(row, dict) and row.get("name") == name),
                    None,
                )
                if _lexists(target):
                    cleanup_identity = claim.get("cleanup_identity") if isinstance(claim, dict) else None
                    if not isinstance(cleanup_identity, dict) or _tree_cleanup_identity(target) != cleanup_identity:
                        raise ProviderError(f"new Skill changed before rollback: {name}")
                self._prevalidate_backup_target(Path("skills") / name, marker)
            for name in self.migrated_skill_targets:
                self._prevalidate_backup_target(Path("skills-migrated") / name, marker)

        if self.committed_providers:
            claim_rows = marker.get("provider_claims") or []
            for spec in self.specs:
                target = self.provider_targets.get(spec.provider_id)
                claim = next(
                    (
                        row
                        for row in claim_rows
                        if isinstance(row, dict) and row.get("provider_id") == spec.provider_id
                    ),
                    None,
                )
                if target is not None and _lexists(target):
                    expected = claim.get("target_cleanup_identity") if isinstance(claim, dict) else None
                    if not isinstance(expected, dict) or _tree_cleanup_identity(target) != expected:
                        raise ProviderError(f"new Provider changed before rollback: {spec.provider_id}")
                self._prevalidate_backup_target(_provider_backup_relative(spec), marker)
            for name, existed in (
                (RUNTIME_MANIFEST, self.old_runtime_present),
                (INSTALL_RECEIPT, self.old_receipt_present),
            ):
                target = self.managed_root / name
                if _lexists(target):
                    durable = marker.get(
                        "runtime_target_identity" if name == RUNTIME_MANIFEST else "receipt_target_identity"
                    )
                    if (
                        not isinstance(durable, dict)
                        or _provider_cache.regular_file_cleanup_identity(target) != durable
                    ):
                        raise ProviderError(f"new metadata changed before rollback: {name}")
                if existed:
                    self._prevalidate_backup_target(Path("metadata") / name, marker)
            metadata_root = self.managed_root / "metadata"
            if _lexists(metadata_root):
                durable = marker.get("metadata_target_cleanup_identity")
                if not isinstance(durable, dict) or _tree_cleanup_identity(metadata_root) != durable:
                    raise ProviderError("new Provider metadata changed before rollback")
            if self.old_metadata_present:
                self._prevalidate_backup_target(Path("metadata-directory"), marker)
        self._prevalidate_contract_activation_rollback(marker)

    def _publish_retained_restore_path(self, operation: dict[str, Any]) -> None:
        target = Path(str(operation["target"]))
        desired = operation.get("desired")
        if not isinstance(desired, dict):
            raise ProviderError("retained restore operation has no desired identity")
        kind = str(desired.get("kind") or "")
        if kind == "absent":
            if _lexists(target):
                raise ProviderError(f"retained restore target was not removed: {target}")
            return
        source_text = str(operation.get("source") or "")
        if not source_text:
            raise ProviderError("retained restore operation has no staged source")
        source = Path(source_text)
        if not _path_matches_durable_identity(source, desired):
            raise ProviderError(f"retained restore staged source changed: {source}")
        if _lexists(target):
            raise ProviderError(f"retained restore target appeared before publication: {target}")
        if kind == "symlink":
            _provider_cache.claim_symlink_no_replace(
                source,
                target,
                expected_source_identity=(int(desired["device"]), int(desired["inode"])),
                expected_link_target=str(desired["link_target"]),
            )
        else:
            root_identity = (
                desired.get("cleanup_identity", {}).get("root_identity")
                if kind == "directory"
                else [desired.get("device"), desired.get("inode")]
            )
            if not isinstance(root_identity, list) or len(root_identity) != 2:
                raise ProviderError("retained restore source has no durable object identity")
            _provider_cache.claim_path_no_replace(
                source,
                target,
                expected_source_identity=(int(root_identity[0]), int(root_identity[1])),
            )
        if not _path_matches_durable_identity(target, desired):
            raise ProviderError(f"retained restore target changed during publication: {target}")

    def activate_repository_contracts(
        self,
        candidate_lock: dict[str, Any],
        candidate_compatibility: dict[str, Any],
    ) -> None:
        """Publish candidate repository contracts under this transaction owner."""

        contract_root = CONTRACT_TRANSACTION_ROOT / f".provider-contract-activation-{self.transaction_id}"
        record: dict[str, Any] = {
            "schema_version": "wuyong-provider-contract-activation/v1",
            "phase": "staging",
            "contract_root": str(contract_root),
            "candidate_lock": candidate_lock,
            "candidate_compatibility": candidate_compatibility,
            "operations": [],
        }
        self._journal_state(
            "retained-restore-staging",
            operation_kind="candidate-activation",
            contract_activation=record,
        )
        contract_root.mkdir()
        staged_root = contract_root / "staged"
        backup_root = contract_root / "backup"
        staged_root.mkdir()
        backup_root.mkdir()
        operations: list[dict[str, Any]] = []
        for target, payload in (
            (LOCK_PATH, candidate_lock),
            (COMPATIBILITY_PATH, candidate_compatibility),
        ):
            if _is_indirect(target) or not target.is_file():
                raise ProviderError(f"active repository contract is missing or indirect: {target}")
            staged = staged_root / target.name
            desired = _write_json_atomic_new(staged, payload)
            current = _provider_cache.regular_file_cleanup_identity(target)
            operations.append(
                {
                    "key": target.name,
                    "target": str(target),
                    "staged": str(staged),
                    "backup": str(backup_root / target.name),
                    "current": {"kind": "file", **current},
                    "desired": {"kind": "file", **desired},
                    "state": "pending",
                }
            )
        cleanup_identity = _tree_cleanup_identity(contract_root)
        record.update({"phase": "prechecked", "operations": operations})
        self._journal_state(
            "retained-restore-prechecked",
            contract_activation=record,
            contract_activation_cleanup_identity=cleanup_identity,
        )
        for index, operation in enumerate(operations):
            target = Path(operation["target"])
            staged = Path(operation["staged"])
            backup = Path(operation["backup"])
            if not _path_matches_durable_identity(target, operation["current"]):
                raise ProviderError(f"repository contract changed before activation: {target}")
            operation["state"] = "backup-ready"
            record.update({"phase": "committing", "operation_index": index, "operations": operations})
            self._journal_state(
                "retained-restore-committing",
                contract_activation=record,
                contract_activation_cleanup_identity=cleanup_identity,
            )
            _provider_cache.claim_path_no_replace(
                target,
                backup,
                expected_source_identity=(int(operation["current"]["device"]), int(operation["current"]["inode"])),
            )
            cleanup_identity = _cleanup_identity_with_file(
                cleanup_identity,
                f"backup/{target.name}",
                file_identity=operation["current"],
            )
            operation["state"] = "backup-moved"
            self._journal_state(
                "retained-restore-committing",
                contract_activation=record,
                contract_activation_cleanup_identity=cleanup_identity,
            )
            _provider_cache.claim_path_no_replace(
                staged,
                target,
                expected_source_identity=(int(operation["desired"]["device"]), int(operation["desired"]["inode"])),
            )
            cleanup_identity = _cleanup_identity_without_subtree(
                cleanup_identity,
                f"staged/{target.name}",
            )
            operation["state"] = "published"
            record.update({"operation_index": index + 1, "operations": operations})
            self._journal_state(
                "retained-restore-committing",
                contract_activation=record,
                contract_activation_cleanup_identity=cleanup_identity,
            )
        record["phase"] = "activated"
        self._journal_state(
            "providers-verified",
            operation_kind="candidate-activation",
            contract_activation=record,
            contract_activation_cleanup_identity=cleanup_identity,
        )
        self.snapshot_repository_contracts = (
            backup_root / LOCK_PATH.name,
            backup_root / COMPATIBILITY_PATH.name,
        )
        self._contract_activation = record

    def _prevalidate_contract_activation_rollback(self, marker: dict[str, Any]) -> None:
        record = marker.get("contract_activation")
        if not isinstance(record, dict):
            return
        operations = record.get("operations")
        if not isinstance(operations, list):
            raise ProviderError("repository contract activation operation list is malformed")
        for operation in operations:
            if not isinstance(operation, dict):
                raise ProviderError("repository contract activation operation is malformed")
            target = Path(str(operation.get("target") or ""))
            current = operation.get("current")
            desired = operation.get("desired")
            backup = Path(str(operation.get("backup") or ""))
            if not isinstance(current, dict) or not isinstance(desired, dict):
                raise ProviderError("repository contract activation identity is malformed")
            if not (
                _path_matches_durable_identity(target, current)
                or _path_matches_durable_identity(target, desired)
                or (not _lexists(target) and _path_matches_durable_identity(backup, current))
            ):
                raise ProviderError(f"repository contract target is neither current nor candidate: {target}")
        contract_root = Path(str(record.get("contract_root") or ""))
        expected = marker.get("contract_activation_cleanup_identity")
        if _lexists(contract_root) and (
            not isinstance(expected, dict) or _tree_cleanup_identity(contract_root) != expected
        ):
            raise ProviderError("repository contract activation stage changed")

    def _rollback_contract_activation(self, marker: dict[str, Any]) -> None:
        record = marker.get("contract_activation")
        if not isinstance(record, dict):
            return
        self._prevalidate_contract_activation_rollback(marker)
        cleanup_identity = marker.get("contract_activation_cleanup_identity")
        for operation in reversed(record["operations"]):
            target = Path(operation["target"])
            backup = Path(operation["backup"])
            desired = operation["desired"]
            current = operation["current"]
            if _path_matches_durable_identity(target, desired):
                _remove_path_from_durable_identity(target, desired, f"candidate repository contract {target.name}")
            if not _lexists(target) and _lexists(backup):
                _restore_path_no_replace(
                    backup,
                    target,
                    f"active repository contract {target.name}",
                    expected_file=(
                        int(current["bytes"]),
                        str(current["sha256"]),
                        int(current["device"]),
                        int(current["inode"]),
                    ),
                )
                if not isinstance(cleanup_identity, dict):
                    raise ProviderError("repository contract activation stage has no durable identity")
                cleanup_identity = _cleanup_identity_without_subtree(
                    cleanup_identity,
                    f"backup/{target.name}",
                )
            if not _path_matches_durable_identity(target, current):
                raise ProviderError(f"active repository contract was not restored: {target}")
        record = dict(record)
        record["phase"] = "rolled-back"
        self._journal_state(
            "retained-restore-rollback-ready",
            contract_activation=record,
            contract_activation_cleanup_identity=cleanup_identity,
        )
        contract_root = Path(record["contract_root"])
        if _lexists(contract_root):
            if not isinstance(cleanup_identity, dict):
                raise ProviderError("repository contract activation cleanup identity is missing")
            _remove_tree_exact_manifest(contract_root, cleanup_identity, "repository contract activation stage")
        self._contract_activation = None

    def _prevalidate_retained_restore_rollback(
        self,
        marker: dict[str, Any],
        operations: list[dict[str, Any]],
    ) -> None:
        self._prevalidate_backup_target(Path("retained-stable-generation"), marker)
        _prevalidate_backup_tree_exact(self.transaction_root, marker)
        for operation in operations:
            target = Path(str(operation.get("target") or ""))
            current = operation.get("current")
            desired = operation.get("desired")
            if not isinstance(current, dict) or not isinstance(desired, dict):
                raise ProviderError("retained restore operation identity is malformed")
            if _path_matches_durable_identity(target, current):
                continue
            if _path_matches_durable_identity(target, desired):
                continue
            if not _lexists(target):
                backup_relative = operation.get("backup_relative")
                external_backup = operation.get("external_backup")
                if (
                    current.get("kind") == "absent"
                    or isinstance(backup_relative, str)
                    or isinstance(external_backup, str)
                ):
                    continue
            raise ProviderError(f"retained restore target is neither current nor desired: {target}")

    def _rollback_retained_restore(
        self,
        error: BaseException,
        operations: list[dict[str, Any]],
        *,
        precommit_unchanged: bool = False,
    ) -> dict[str, Any]:
        marker = _load_json(
            self.transaction_root / TRANSACTION_MARKER,
            "retained restore rollback journal",
        )
        problems: list[str] = []
        contract_stage_identity = marker.get("retained_contract_stage_cleanup_identity")
        try:
            self._prevalidate_retained_restore_rollback(marker, operations)
        except Exception as exc:
            problems.append(f"rollback prevalidation failed: {exc}")
        if not problems:
            marker_record = dict(marker.get("retained_restore") or {})
            marker_record["phase"] = "rollback"
            self._journal_state(
                "retained-restore-rollback-ready",
                retained_restore=marker_record,
            )
            marker = _load_json(
                self.transaction_root / TRANSACTION_MARKER,
                "retained restore rollback journal",
            )
            for operation in reversed(operations):
                target = Path(str(operation["target"]))
                current = operation["current"]
                desired = operation["desired"]
                try:
                    if _path_matches_durable_identity(target, desired) and desired.get("kind") != "absent":
                        _remove_path_from_durable_identity(
                            target,
                            desired,
                            f"retained restore target {operation['key']}",
                        )
                    backup_relative = operation.get("backup_relative")
                    external_backup_text = operation.get("external_backup")
                    if isinstance(external_backup_text, str) and not _lexists(target):
                        external_backup = Path(external_backup_text)
                        if not _path_matches_durable_identity(external_backup, current):
                            raise ProviderError("repository contract backup changed")
                        _restore_path_no_replace(
                            external_backup,
                            target,
                            f"retained repository contract {operation['key']}",
                            expected_file=(
                                int(current["bytes"]),
                                str(current["sha256"]),
                                int(current["device"]),
                                int(current["inode"]),
                            ),
                        )
                        if not isinstance(contract_stage_identity, dict):
                            raise ProviderError("repository contract stage has no durable cleanup identity")
                        contract_stage_identity = _cleanup_identity_without_subtree(
                            contract_stage_identity,
                            f"backup/{target.name}",
                        )
                    elif isinstance(backup_relative, str) and not _lexists(target):
                        self._restore_backup_target(Path(backup_relative), target, marker)
                    if not _path_matches_durable_identity(target, current):
                        raise ProviderError("current object was not restored exactly")
                except Exception as exc:
                    problems.append(f"{operation.get('key')}: {exc}")
            if not problems:
                self._journal_state(
                    "retained-restore-rollback-ready",
                    retained_restore=marker_record,
                    retained_contract_stage_cleanup_identity=contract_stage_identity,
                )
                marker = _load_json(
                    self.transaction_root / TRANSACTION_MARKER,
                    "retained restore rollback cleanup journal",
                )
        success_status = (
            "precommit-aborted-current-unchanged"
            if precommit_unchanged
            else "current-restored"
        )
        failure = {
            "schema_version": "wuyong-provider-rollback-receipt/v1",
            "rollback_id": self.transaction_id,
            "status": success_status if not problems else "rollback-incomplete",
            "target_root": str(self.target_root.resolve(strict=False)),
            "error": str(error),
            "recovery_problems": list(problems),
            "failed_at": _utc_now(),
        }
        try:
            _write_json_atomic_new(
                self.managed_root / f"provider-rollback-failure-{self.transaction_id}.json",
                failure,
            )
        except Exception as exc:
            problems.append(f"rollback failure receipt could not be written: {exc}")
        if not problems:
            retained_record = marker.get("retained_restore")
            contract_stage_text = (
                retained_record.get("contract_stage_root")
                if isinstance(retained_record, dict)
                else None
            )
            contract_identity = marker.get("retained_contract_stage_cleanup_identity")
            if isinstance(contract_stage_text, str) and _lexists(Path(contract_stage_text)):
                try:
                    if not isinstance(contract_identity, dict):
                        raise ProviderError("retained repository contract stage has no durable identity")
                    _remove_tree_exact_manifest(
                        Path(contract_stage_text),
                        contract_identity,
                        "retained repository contract stage",
                    )
                except Exception as exc:
                    problems.append(f"repository contract stage cleanup failed: {exc}")
        if not problems:
            cleanup = self._cleanup_success()
            if cleanup.get("status") != "completed":
                problems.extend(str(value) for value in cleanup.get("warnings") or [])
        failure["status"] = success_status if not problems else "rollback-incomplete"
        failure["recovery_problems"] = list(problems)
        return failure

    def _abandon_retained_restore_staging(self, error: BaseException) -> dict[str, Any]:
        """Release the canonical lock without claiming partial private output."""

        marker_path = self.transaction_root / TRANSACTION_MARKER
        marker = _load_json(marker_path, "retained restore precommit journal")
        record = marker.get("retained_restore")
        if not isinstance(record, dict) or record.get("phase") != "staging":
            raise ProviderError("retained restore staging failure has no durable precommit record")
        abandoned_record = dict(record)
        abandoned_record.update(
            {
                "phase": "abandoned-precommit",
                "error": str(error),
                "abandoned_at": _utc_now(),
            }
        )
        self._journal_state(
            "abandoned-private-staging",
            operation_kind="retained-generation-restore",
            retained_restore=abandoned_record,
        )
        marker = _load_json(marker_path, "abandoned retained restore journal")
        released = self.transaction_root / "released-install-lock"
        _release_install_lock_exact(self.managed_root / INSTALL_LOCK, released, marker)
        preserved_count = len(_retained_restore_abandoned_directories(self.managed_root))
        return {
            "schema_version": "wuyong-provider-rollback-receipt/v1",
            "rollback_id": self.transaction_id,
            "status": "precommit-aborted-current-unchanged",
            "target_root": str(self.target_root.resolve(strict=False)),
            "error": str(error),
            "private_staging_preserved": True,
            "manual_cleanup_required": True,
            "retained_transaction_limit": MAX_RETAINED_RESTORE_ABANDONED,
            "preserved_retained_transactions": preserved_count,
            "transaction_root": str(self.transaction_root),
            "failed_at": _utc_now(),
        }

    def restore_retained_generation(self, *, fail_at: str = "") -> dict[str, Any]:
        """Restore the retained generation through this transaction journal."""

        active = _active_installation(self.target_root, self.skills)
        if active is None:
            raise ProviderError("rollback requires an active managed installation")
        current_id = str(active["installation_id"])
        stable_snapshot = self.managed_root / PREVIOUS_INSTALL
        previous = _load_previous_snapshot(stable_snapshot, self.target_root, current_id, self.skills)
        previous_id = str(previous["previous_installation_id"])
        current_snapshot = self.transaction_root / "retained-current-snapshot"
        restore_stage = self.transaction_root / "retained-restore-stage"
        contract_stage_root = (
            CONTRACT_TRANSACTION_ROOT / f".provider-contract-restore-{self.transaction_id}"
        )
        record: dict[str, Any] = {
            "schema_version": "wuyong-provider-retained-restore/v1",
            "phase": "staging",
            "from_installation_id": current_id,
            "to_installation_id": previous_id,
            "stable_snapshot": str(stable_snapshot),
            "current_snapshot": str(current_snapshot),
            "restore_stage": str(restore_stage),
            "contract_stage_root": str(contract_stage_root),
            "operations": [],
        }
        self._journal_state(
            "retained-restore-staging",
            operation_kind="retained-generation-restore",
            retained_restore=record,
        )
        captured = _capture_installation_snapshot(
            self.target_root,
            current_snapshot,
            self.skills,
            active_installation_id=previous_id,
        )
        if captured is None or captured.get("previous_installation_id") != current_id:
            raise ProviderError("current installation could not be captured for rollback recovery")
        self._test_pause("retained-restore-private-output")
        restore_stage.mkdir()
        contract_stage_root.mkdir()
        (contract_stage_root / "staged").mkdir()
        (contract_stage_root / "backup").mkdir()
        operations: list[dict[str, Any]] = []

        def add_operation(key: str, target: Path, source: Path | None) -> None:
            desired = _durable_path_identity(source) if source is not None else {"kind": "absent"}
            source_relative: str | None = None
            if source is not None:
                try:
                    source_relative = source.relative_to(restore_stage).as_posix()
                except ValueError:
                    source_relative = None
            operations.append(
                {
                    "key": key,
                    "target": str(target.expanduser().absolute()),
                    "source": str(source.expanduser().absolute()) if source is not None else None,
                    "source_relative": source_relative,
                    "current": _durable_path_identity(target),
                    "desired": desired,
                    "state": "pending",
                }
            )

        desired_targets: set[Path] = set()
        for row in previous["providers"]:
            staged = restore_stage / "providers" / str(row["id"])
            _safe_copy_tree(Path(str(row["source"])), staged)
            target = Path(str(row["target"])).expanduser().absolute()
            desired_targets.add(target)
            add_operation(f"provider:{row['id']}", target, staged)
        for active_row in active["providers"]:
            target = Path(str(active_row["source"])).expanduser().absolute()
            if target not in desired_targets:
                add_operation(f"retired-provider:{active_row['id']}", target, None)
        for row in previous["skills"]:
            staged = restore_stage / "skills" / str(row["name"])
            staged.parent.mkdir(parents=True, exist_ok=True)
            if row["kind"] == "directory":
                _safe_copy_tree(Path(str(row["source"])), staged)
            else:
                os.symlink(str(row["link_source"]), staged, target_is_directory=True)
            add_operation(f"skill:{row['name']}", Path(str(row["target"])), staged)
        staged_metadata = restore_stage / "metadata"
        _safe_copy_tree(Path(str(previous["metadata_source"])), staged_metadata)
        add_operation("metadata", self.managed_root / "metadata", staged_metadata)
        for filename, source_key in (
            (RUNTIME_MANIFEST, "runtime_source"),
            (INSTALL_RECEIPT, "receipt_source"),
        ):
            staged = restore_stage / filename
            shutil.copy2(Path(str(previous[source_key])), staged)
            add_operation(filename, self.managed_root / filename, staged)
        for target, source_key in (
            (LOCK_PATH, "repository_lock_source"),
            (COMPATIBILITY_PATH, "repository_compatibility_source"),
        ):
            staged = contract_stage_root / "staged" / target.name
            shutil.copy2(Path(str(previous[source_key])), staged)
            add_operation(f"repository:{target.name}", target, staged)
            operations[-1]["external_contract"] = True
        add_operation("retained-snapshot", stable_snapshot, current_snapshot)
        rollback_receipt = {
            "schema_version": "wuyong-provider-rollback-receipt/v1",
            "rollback_id": self.transaction_id,
            "status": "success",
            "target_root": str(self.target_root.resolve(strict=True)),
            "from_installation_id": current_id,
            "to_installation_id": previous_id,
            "retained_generations": 1,
            "repository_active_lock_restored": True,
            "global_side_effects": [],
            "completed_at": _utc_now(),
        }
        receipt_stage = restore_stage / ROLLBACK_RECEIPT
        _write_json_atomic_new(receipt_stage, rollback_receipt)
        add_operation("rollback-receipt", self.managed_root / ROLLBACK_RECEIPT, receipt_stage)

        for operation in operations:
            source = Path(str(operation["source"])) if operation.get("source") else None
            if source is not None and not _path_matches_durable_identity(source, operation["desired"]):
                raise ProviderError(f"retained restore stage identity mismatch: {operation['key']}")
        stage_identity = _tree_cleanup_identity(restore_stage)
        current_snapshot_identity = _tree_cleanup_identity(current_snapshot)
        contract_stage_identity = _tree_cleanup_identity(contract_stage_root)
        record.update({"phase": "prechecked", "operations": operations})
        self._journal_state(
            "retained-restore-prechecked",
            retained_restore=record,
            retained_restore_stage_cleanup_identity=stage_identity,
            retained_current_snapshot_cleanup_identity=current_snapshot_identity,
            retained_contract_stage_cleanup_identity=contract_stage_identity,
        )
        self._test_pause("retained-restore-prechecked")

        restored_count = 0
        try:
            if fail_at == "rollback:corrupt-restore-stage":
                first_file = next(
                    path
                    for path in (restore_stage / "providers").rglob("*")
                    if path.is_file()
                )
                first_file.write_bytes(first_file.read_bytes() + b"\ncorrupted-after-copy\n")
                # The test-only mutation is an explicit operation, so record
                # its complete cleanup identity before asking the ordinary
                # desired-payload check to reject it.  An unrelated path or
                # object replacement still cannot be learned by recovery.
                stage_identity = _tree_cleanup_identity(restore_stage)
                self._journal_state(
                    "retained-restore-prechecked",
                    retained_restore=record,
                    retained_restore_stage_cleanup_identity=stage_identity,
                    retained_current_snapshot_cleanup_identity=current_snapshot_identity,
                    retained_contract_stage_cleanup_identity=contract_stage_identity,
                )
            for operation in operations:
                source = Path(str(operation["source"])) if operation.get("source") else None
                if source is not None and not _path_matches_durable_identity(source, operation["desired"]):
                    raise ProviderError(f"retained restore stage identity mismatch: {operation['key']}")
            self._journal_state("backup-root-intent", backup_root_path=str(self.backup_root))
            self.backup_root.mkdir()
            backup_root_identity = list(_path_identity(self.backup_root))
            self._journal_state(
                "backup-root-ready",
                backup_root_identity=backup_root_identity,
                backup_directory_identities={".": backup_root_identity},
                backup_claims=[],
                retained_restore=record,
            )
            for index, operation in enumerate(operations):
                target = Path(str(operation["target"]))
                if not _path_matches_durable_identity(target, operation["current"]):
                    raise ProviderError(f"retained restore current target changed: {operation['key']}")
                backup_relative = Path("retained-current") / f"{index:03d}"
                if operation["current"].get("kind") != "absent":
                    if operation.get("external_contract") is True:
                        external_backup = contract_stage_root / "backup" / target.name
                        operation["external_backup"] = str(external_backup)
                        operation["state"] = "backup-ready"
                        record.update({"phase": "committing", "operations": operations, "operation_index": index})
                        self._journal_state(
                            "retained-restore-committing",
                            retained_restore=record,
                            retained_contract_stage_cleanup_identity=contract_stage_identity,
                        )
                        current_identity = operation["current"]
                        _provider_cache.claim_path_no_replace(
                            target,
                            external_backup,
                            expected_source_identity=(
                                int(current_identity["device"]),
                                int(current_identity["inode"]),
                            ),
                        )
                        contract_stage_identity = _cleanup_identity_with_file(
                            contract_stage_identity,
                            f"backup/{target.name}",
                            file_identity=current_identity,
                        )
                    else:
                        self._backup(
                            target,
                            backup_relative,
                            allow_indirect=operation["current"].get("kind") == "symlink",
                        )
                        operation["backup_relative"] = backup_relative.as_posix()
                operation["state"] = "backup-moved"
                record.update({"phase": "committing", "operations": operations, "operation_index": index})
                self._journal_state(
                    "retained-restore-committing",
                    retained_restore=record,
                    retained_contract_stage_cleanup_identity=contract_stage_identity,
                )
                self._publish_retained_restore_path(operation)
                source_relative = operation.get("source_relative")
                if isinstance(source_relative, str):
                    stage_identity = _cleanup_identity_without_subtree(stage_identity, source_relative)
                elif operation.get("external_contract") is True:
                    contract_stage_identity = _cleanup_identity_without_subtree(
                        contract_stage_identity,
                        f"staged/{target.name}",
                    )
                operation["state"] = "published"
                record.update({"operations": operations, "operation_index": index + 1})
                self._journal_state(
                    "retained-restore-committing",
                    retained_restore=record,
                    retained_restore_stage_cleanup_identity=stage_identity,
                    retained_contract_stage_cleanup_identity=contract_stage_identity,
                )
                restored_count += 1
                if fail_at == "rollback:mid-commit" and restored_count == 1:
                    raise ProviderError("injected historical rollback mid-commit failure")

            restored_catalog, restored_lock, restored_compatibility, restored_specs = load_contracts()
            previous_runtime = _load_json(self.managed_root / RUNTIME_MANIFEST, "restored Provider runtime")
            if (
                previous_runtime.get("catalog_digest") != _canonical_digest(restored_catalog)
                or previous_runtime.get("lock_digest") != _canonical_digest(restored_lock)
                or previous_runtime.get("compatibility_digest") != _canonical_digest(restored_compatibility)
            ):
                raise ProviderError("restored repository contracts do not match the restored runtime")
            if _runtime_report(
                self.target_root,
                restored_specs,
                catalog=restored_catalog,
                lock=restored_lock,
                compatibility=restored_compatibility,
                execute_doctor=True,
                validate_generation=True,
            ).get("status") != "pass":
                raise ProviderError("restored Provider doctor failed")
            record["phase"] = "cross-verified"
            self._journal_state("retained-restore-cross-verified", retained_restore=record)
            self._committed = True
            record["phase"] = "receipt-published"
            self._journal_state("retained-restore-receipt-published", retained_restore=record)
            if _lexists(contract_stage_root):
                _remove_tree_exact_manifest(
                    contract_stage_root,
                    contract_stage_identity,
                    "retained repository contract stage",
                )
            cleanup = self._cleanup_success()
            rollback_receipt["transaction_cleanup"] = cleanup
            return rollback_receipt
        except Exception as exc:
            failure = self._rollback_retained_restore(
                exc,
                operations,
                precommit_unchanged=(
                    fail_at == "rollback:corrupt-restore-stage"
                    and restored_count == 0
                    and not _lexists(self.backup_root)
                ),
            )
            raise ProviderError(json.dumps(failure, ensure_ascii=False)) from exc

    def rollback(self, error: BaseException) -> dict[str, Any]:
        if self._committed:
            return {
                "schema_version": "wuyong-provider-install-failure/v1",
                "installation_id": self.transaction_id,
                "status": "not-applicable-after-commit",
                "target_root": str(self.target_root.resolve(strict=False)),
                "error": _bounded_failure_diagnostic(error),
                "legacy_provider_rollback": {
                    "status": "not-applicable-after-commit",
                    "attempt_count": 0,
                    "providers": [],
                    "problems": [],
                },
                "rollback_problems": [],
                "failed_at": _utc_now(),
            }
        problems: list[str] = []
        marker = _load_json(
            self.transaction_root / TRANSACTION_MARKER,
            "Provider transaction rollback journal",
        )
        try:
            self._prevalidate_rollback(marker)
        except Exception as exc:
            return {
                "schema_version": "wuyong-provider-install-failure/v1",
                "installation_id": self.transaction_id,
                "status": "rollback-incomplete",
                "target_root": str(self.target_root.resolve(strict=False)),
                "error": _bounded_failure_diagnostic(error),
                "legacy_provider_rollback": {
                    "status": "not-started",
                    "attempt_count": 0,
                    "providers": [],
                    "problems": [str(exc)],
                },
                "rollback_problems": [f"rollback prevalidation failed: {exc}"],
                "failed_at": _utc_now(),
            }
        legacy_rollback = {"status": "not-requested", "attempt_count": 0, "providers": [], "problems": []}
        try:
            legacy_rollback = self._restore_claimed_legacy_targets()
            problems.extend(
                f"legacy Provider rollback failed: {problem}"
                for problem in legacy_rollback.get("problems", [])
            )
        except Exception as exc:
            problems.append(f"legacy Provider rollback failed: {exc}")
            legacy_rollback = {
                "status": "incomplete",
                "attempt_count": 1,
                "providers": [],
                "problems": [str(exc)],
            }
        # Keep the actual legacy attempt available if a later rollback step
        # itself raises before the outer failure receipt can be constructed.
        self._rollback_result = legacy_rollback
        stable_previous = self.managed_root / PREVIOUS_INSTALL
        old_previous = self.backup_root / "previous-install-generation"
        if self.previous_snapshot_promoted or self.old_previous_snapshot_present:
            try:
                if _lexists(stable_previous):
                    failed = self.transaction_root / "failed-new" / PREVIOUS_INSTALL
                    failed.parent.mkdir(parents=True, exist_ok=True)
                    promoted_identity = marker.get("previous_snapshot_cleanup_identity")
                    if not isinstance(promoted_identity, dict):
                        raise ProviderError("promoted previous snapshot has no durable identity")
                    _restore_path_no_replace(
                        stable_previous,
                        failed,
                        "failed promoted previous snapshot",
                        expected_tree=promoted_identity,
                    )
                if self.old_previous_snapshot_present and _lexists(old_previous):
                    old_identity = marker.get("old_previous_snapshot_cleanup_identity")
                    if not isinstance(old_identity, dict):
                        raise ProviderError("older previous snapshot has no durable identity")
                    _restore_path_no_replace(
                        old_previous,
                        stable_previous,
                        "older previous snapshot",
                        expected_tree=old_identity,
                    )
            except Exception as exc:
                problems.append(f"previous installation snapshot rollback failed: {exc}")
        if self.committed_skills:
            for name, target in reversed(list(self.skill_targets.items())):
                try:
                    if _lexists(target):
                        claim = next(
                            (
                                row
                                for row in marker.get("skill_claims") or []
                                if isinstance(row, dict) and row.get("name") == name
                            ),
                            None,
                        )
                        cleanup_identity = claim.get("cleanup_identity") if isinstance(claim, dict) else None
                        if not isinstance(cleanup_identity, dict):
                            raise ProviderError(f"Skill rollback has no durable directory identity: {name}")
                        _remove_tree_exact_manifest(target, cleanup_identity, f"new Skill {name}")
                    self._restore_backup_target(Path("skills") / name, target, marker)
                except Exception as exc:
                    problems.append(f"Skill rollback failed for {name}: {exc}")
            for name, target in reversed(list(self.migrated_skill_targets.items())):
                try:
                    if _lexists(target):
                        problems.append(f"visible Skill rollback target unexpectedly exists: {target}")
                    else:
                        self._restore_backup_target(Path("skills-migrated") / name, target, marker)
                except Exception as exc:
                    problems.append(f"visible Skill rollback failed for {name}: {exc}")
        if self.committed_providers:
            for spec in reversed(self.specs):
                target = self.provider_targets.get(spec.provider_id)
                relative = _provider_backup_relative(spec)
                try:
                    if target is not None and _lexists(target):
                        claim = next(
                            (
                                row
                                for row in marker.get("provider_claims") or []
                                if isinstance(row, dict) and row.get("provider_id") == spec.provider_id
                            ),
                            None,
                        )
                        cleanup_identity = claim.get("target_cleanup_identity") if isinstance(claim, dict) else None
                        if not isinstance(cleanup_identity, dict):
                            raise ProviderError(
                                f"Provider rollback has no durable target identity: {spec.provider_id}"
                            )
                        _remove_tree_exact_manifest(
                            target,
                            cleanup_identity,
                            f"new Provider {spec.provider_id}",
                        )
                    if target is not None:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        self._restore_backup_target(relative, target, marker)
                except Exception as exc:
                    problems.append(f"Provider rollback failed for {spec.provider_id}: {exc}")
            for name, existed in ((RUNTIME_MANIFEST, self.old_runtime_present), (INSTALL_RECEIPT, self.old_receipt_present)):
                target = self.managed_root / name
                try:
                    if _lexists(target):
                        identity_field = "runtime_target_identity" if name == RUNTIME_MANIFEST else "receipt_target_identity"
                        identity = marker.get(identity_field)
                        if not isinstance(identity, dict):
                            raise ProviderError(f"new metadata target has no durable identity: {name}")
                        _delete_file_from_durable_identity(target, identity, f"new metadata {name}")
                    if existed:
                        self._restore_backup_target(Path("metadata") / name, target, marker)
                except Exception as exc:
                    problems.append(f"metadata rollback failed for {name}: {exc}")
            metadata_root = self.managed_root / "metadata"
            try:
                if _lexists(metadata_root):
                    identity = marker.get("metadata_target_cleanup_identity")
                    if not isinstance(identity, dict):
                        raise ProviderError("new Provider identity metadata has no durable identity")
                    _remove_tree_exact_manifest(metadata_root, identity, "new Provider identity metadata")
                if self.old_metadata_present:
                    self._restore_backup_target(Path("metadata-directory"), metadata_root, marker)
            except Exception as exc:
                problems.append(f"identity metadata rollback failed: {exc}")
        if not problems:
            try:
                self._rollback_contract_activation(marker)
                marker = _load_json(
                    self.transaction_root / TRANSACTION_MARKER,
                    "Provider transaction rollback journal",
                )
            except Exception as exc:
                problems.append(f"repository contract rollback failed: {exc}")
        failure = {
            "schema_version": "wuyong-provider-install-failure/v1",
            "installation_id": self.transaction_id,
            "status": "rolled-back" if not problems else "rollback-incomplete",
            "target_root": str(self.target_root.resolve(strict=True)),
            "error": _bounded_failure_diagnostic(error),
            "legacy_provider_rollback": legacy_rollback,
            "rollback_problems": list(problems),
            "failed_at": _utc_now(),
        }
        durable = self.managed_root / f"provider-install-failure-{self.transaction_id}.json"
        try:
            _write_json_atomic_new(durable, failure)
            _retain_owned_failure_receipts(
                self.managed_root,
                prefix="provider-install-failure",
                schema_version="wuyong-provider-install-failure/v1",
                identifier_field="installation_id",
                target_root=self.target_root,
            )
        except Exception as exc:
            problems.append(f"durable failure receipt could not be written or retained: {exc}")
        # Both immutable receipts describe the same completed restoration
        # attempt.  Late publication/cleanup failures are appended through the
        # existing cleanup-warning record, never by rewriting either receipt.
        transaction_receipt = self.transaction_root / "failure-receipt.json"
        failure_receipt_identity: dict[str, Any] | None = None
        try:
            failure_receipt_identity = _write_json_atomic_new(transaction_receipt, failure)
        except Exception as exc:
            problems.append(f"transaction failure receipt could not be written: {exc}")
        try:
            if failure_receipt_identity is None:
                raise ProviderError("transaction failure receipt has no durable identity")
            self._journal_state(
                "rollback-cleanup-ready",
                failure_receipt_identity=failure_receipt_identity,
            )
        except Exception as exc:
            problems.append(f"rollback cleanup ownership journal could not be written: {exc}")
            failure["status"] = "rollback-incomplete"
            failure["rollback_problems"] = list(problems)
        lock = self.managed_root / INSTALL_LOCK
        released = self.transaction_root / "released-install-lock"
        if not problems and not _lexists(lock):
            try:
                _released_lock_owner(
                    released,
                    transaction_id=self.transaction_id,
                    lock_nonce=self._lock_nonce,
                    transaction_root=self.transaction_root,
                )
            except ProviderError as exc:
                problems.append(f"Provider transaction lock cleanup failed: {exc}")
        if not problems and _lexists(lock):
            try:
                if _is_indirect(lock) or not lock.is_dir():
                    raise ProviderError("Provider transaction lock is indirect or has the wrong type")
                owner = lock / TRANSACTION_OWNER
                if _is_indirect(owner) or not owner.is_file():
                    raise ProviderError("Provider transaction lock owner is missing or indirect")
                payload = _load_json(owner, "Provider transaction owner journal")
                if payload.get("transaction_id") != self.transaction_id or payload.get("lock_nonce") != self._lock_nonce:
                    raise ProviderError("Provider transaction lock ownership changed during rollback")
                if {child.name for child in lock.iterdir()} != {TRANSACTION_OWNER}:
                    raise ProviderError("Provider transaction lock contains unknown entries")
                _release_install_lock_exact(lock, released, marker)
            except Exception as exc:
                problems.append(f"Provider transaction lock cleanup failed: {exc}")
        if not problems and _lexists(self.transaction_root):
            try:
                if _is_indirect(self.transaction_root) or not self.transaction_root.is_dir():
                    raise ProviderError("Provider transaction directory is indirect or has the wrong type")
                allowed = {
                    TRANSACTION_MARKER,
                    TRANSACTION_JOURNAL_SECONDARY,
                    "backup",
                    "cache-view",
                    "cache-view-stage",
                    "failed-new",
                    "runtime-candidate.json",
                    "receipt-candidate.json",
                    "failure-receipt.json",
                    "legacy-receipt-candidate.json",
                    "identity-metadata",
                    "legacy-stage",
                    "post-commit-verification",
                    "previous-install-candidate",
                    "retained-current-snapshot",
                    "retained-restore-stage",
                    "released-install-lock",
                    "s",
                    "skill-stage",
                }
                unknown = {child.name for child in self.transaction_root.iterdir()} - allowed
                if unknown:
                    raise ProviderError(
                        "Provider transaction rollback contains unknown entries; preserved: "
                        + ", ".join(sorted(unknown))
                    )
                marker = _load_json(self.transaction_root / TRANSACTION_MARKER, "Provider transaction rollback journal")
                if marker.get("transaction_id") != self.transaction_id or marker.get("lock_nonce") != self._lock_nonce:
                    raise ProviderError("Provider transaction rollback journal identity changed; preserved")
                _remove_transaction_tree_exact(self.transaction_root, marker, self.lock)
            except Exception as exc:
                problems.append(f"Provider transaction directory cleanup failed: {exc}")
        failure["status"] = "rolled-back" if not problems else "rollback-incomplete"
        failure["rollback_problems"] = list(problems)
        if problems:
            _cleanup_root, cleanup_intent, cleanup_result = _transaction_cleanup_paths(
                self.managed_root, self.transaction_id,
            )
            warning_path = _transaction_cleanup_warning_path(self.managed_root, self.transaction_id)
            warning = {
                "schema_version": "wuyong-provider-transaction-cleanup-warning/v1",
                "transaction_id": self.transaction_id,
                "target_root": str(self.target_root.resolve(strict=False)),
                "status": "deferred",
                "warnings": [
                    "original installation failure: " + failure["error"],
                    *[_bounded_verification_diagnostic(problem, 2048) for problem in problems],
                ],
                "cleanup_intent": str(cleanup_intent),
                "cleanup_result": str(cleanup_result),
                "recorded_at": _utc_now(),
            }
            try:
                _write_json_atomic_new(warning_path, warning)
            except Exception as diagnostic_error:
                failure["rollback_problems"].append(
                    "durable rollback diagnostic publication failed: "
                    + _bounded_failure_diagnostic(diagnostic_error)
                )
        return failure


# The historical Python class name is a compatibility alias to the exact same
# transaction implementation used by the root installer.  It is not a second
# lifecycle owner.
ExternalDependencyManager = InstallTransaction


def _load_provider_resolver() -> Any:
    hub = ROOT / "wuyong-task-wizard" / "internal-runtime" / "provider-hub"
    path = hub / "provider_resolver.py"
    if str(hub) not in sys.path:
        sys.path.insert(0, str(hub))
    spec = importlib.util.spec_from_file_location("_wuyong_provider_manager_resolver", path)
    if spec is None or spec.loader is None:
        raise ProviderError(f"Provider Hub resolver could not be loaded: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _runtime_report(
    target_root: Path,
    specs: list[ProviderSpec],
    *,
    catalog: dict[str, Any],
    lock: dict[str, Any],
    compatibility: dict[str, Any],
    execute_doctor: bool,
    validate_generation: bool = False,
) -> dict[str, Any]:
    managed_root = target_root / MANAGED_DIRECTORY
    runtime_path = managed_root / RUNTIME_MANIFEST
    if not runtime_path.is_file() or _is_indirect(runtime_path):
        return {"status": "unavailable", "reason": "managed runtime manifest is missing", "providers": []}
    try:
        runtime = _load_json(runtime_path, "Provider runtime")
        expected_digests = {
            "catalog_digest": _canonical_digest(catalog),
            "lock_digest": _canonical_digest(lock),
            "compatibility_digest": _canonical_digest(compatibility),
        }
        for field, expected in expected_digests.items():
            if runtime.get(field) != expected:
                raise ProviderError(f"managed runtime does not match the current active {field}")
        rows = runtime.get("providers")
        if not isinstance(rows, list) or [str(row.get("id") or "") for row in rows if isinstance(row, dict)] != list(PROVIDER_IDS):
            raise ProviderError("managed runtime Provider set/order is not the required active group")
        resolver = _load_provider_resolver()
        if validate_generation and _active_installation(target_root, _parse_public_skills()) is None:
            raise ProviderError("generation report requires a verified installed generation")
    except Exception as exc:
        return {"status": "unavailable", "reason": str(exc), "providers": [], "runtime_manifest": str(runtime_path)}
    results: list[dict[str, Any]] = []
    for provider_spec in specs:
        provider_id = provider_spec.provider_id
        status = "healthy"
        warnings: list[str] = []
        try:
            resolve = resolver.validate_managed_generation if validate_generation else resolver.resolve_provider
            resolve(
                target_root,
                provider_id,
                expected_version=provider_spec.version,
                expected_adapter_version=provider_spec.adapter_version,
            )
        except Exception as exc:
            status = "unavailable"
            warnings.append(str(exc))
        results.append({"provider_id": provider_id, "status": status, "warnings": warnings})
    doctor_result: dict[str, Any] | None = None
    if execute_doctor and all(row["status"] == "healthy" for row in results):
        provider_cli = (target_root if validate_generation else ROOT) / "wuyong-task-wizard" / "scripts" / "provider_cli.py"
        # -B only disables writing bytecode. A retained Skill may contain
        # ignored __pycache__ entries, so administrative doctor must also
        # avoid reading them. A verified regular file cannot parent caches.
        cache_arguments = ["-X", f"pycache_prefix={provider_cli}"] if validate_generation else []
        doctor_environment = dict(os.environ)
        doctor_environment["PYTHONDONTWRITEBYTECODE"] = "1"
        doctor_environment["PYTHONUTF8"] = "1"
        checked = _run_bounded(
            [
                Path(sys.executable).resolve(strict=True),
                "-B",
                *cache_arguments,
                provider_cli,
                "--install-root",
                target_root,
                "doctor",
            ],
            cwd=target_root,
            timeout=DEFAULT_TIMEOUT_SECONDS,
            env=doctor_environment,
        )
        doctor_result = {
            "exit_code": checked.returncode,
            "timed_out": checked.timed_out,
            "truncated": checked.truncated,
            "background_processes_started": checked.background_processes_started,
        }
        if checked.returncode != 0 or checked.timed_out or checked.truncated or checked.background_processes_started:
            for row in results:
                row["status"] = "unavailable"
                row["warnings"].append("Provider Hub doctor failed")
    overall = "pass" if len(results) == len(PROVIDER_IDS) and all(row["status"] == "healthy" for row in results) else "partial"
    return {
        "status": overall,
        "providers": results,
        "runtime_manifest": str(runtime_path),
        **({"doctor": doctor_result} if doctor_result is not None else {}),
    }


def _preflight(
    specs: list[ProviderSpec],
    *,
    lock: dict[str, Any],
    prepared_root: Path | None,
    offline_cache: Path | None,
) -> tuple[Path, dict[str, Any] | None]:
    if sys.version_info < (3, 10):
        raise ProviderError(f"Python >=3.10 is required; found {sys.version.split()[0]}")
    if prepared_root is not None:
        if os.environ.get("WUYONG_PROVIDER_TEST_MODE") != "1":
            raise ProviderError("prepared Provider packages are restricted to explicit deterministic test mode")
        if not prepared_root.is_dir() or _is_indirect(prepared_root):
            raise ProviderError(f"prepared Provider root is unavailable or indirect: {prepared_root}")
        node = Path(sys.executable).resolve(strict=True)
    else:
        node = _resolve_node()
        uv_value = shutil.which("uv.exe" if os.name == "nt" else "uv") or shutil.which("uv")
        if not uv_value:
            raise ProviderError("uv is required for frozen Python Provider installation")
        npm_name = "npm.cmd" if os.name == "nt" else "npm"
        npm_value = shutil.which(npm_name) or shutil.which("npm")
        if not npm_value:
            raise ProviderError("npm is required for local-prefix CodeGraph installation")
        for provider_id in ("graphify", "code-review-graph"):
            lock_root = ROOT / "external-projects" / "locks" / provider_id
            if not (lock_root / "pyproject.toml").is_file() or not (lock_root / "uv.lock").is_file():
                raise ProviderError(f"{provider_id}: checked-in frozen Python dependency files are missing")
        if not (ROOT / "external-projects" / "locks" / "codegraph" / "package-lock.json").is_file():
            raise ProviderError("codegraph: checked-in package-lock.json is missing")
        cache_manifest: dict[str, Any] | None = None
        if offline_cache is not None:
            try:
                cache_manifest = _provider_cache.load_and_verify(offline_cache, lock)
            except (PermissionError, _provider_cache.CacheError) as exc:
                raise ProviderError(str(exc)) from exc
        else:
            cache_manifest = None
    for spec in specs:
        if not spec.version or not str(spec.lock.get("git_commit") or spec.lock.get("artifact_sha256_or_registry_integrity") or ""):
            raise ProviderError(f"{spec.provider_id}: active lock lacks exact source identity")
    return node, locals().get("cache_manifest")


def _preflight_target(target_root: Path) -> None:
    _assert_plain_existing_ancestry(target_root, "Skill install root")
    if _lexists(target_root) and (_is_indirect(target_root) or not target_root.is_dir()):
        raise ProviderError(f"Skill install root is not a plain directory: {target_root}")
    managed = target_root / MANAGED_DIRECTORY
    if _lexists(managed) and (_is_indirect(managed) or not managed.is_dir()):
        raise ProviderError(f"managed Provider root is not a plain directory: {managed}")
    for candidate in (managed / "providers", managed / "metadata", managed / "archify"):
        if _lexists(candidate):
            if _is_indirect(candidate) or not candidate.is_dir():
                raise ProviderError(f"managed Provider path is not a plain directory: {candidate}")
            _assert_plain_ancestry(candidate, target_root.resolve(strict=False), "managed Provider path")
    lock = managed / INSTALL_LOCK
    if _lexists(lock):
        raise ProviderError(f"another Provider installation transaction is active: {lock}")


_TRANSACTION_STATES = {
    "begun",
    "cache-materialization-started",
    "cache-materialized",
    "providers-staged",
    "providers-verified-recorded",
    "snapshot-captured",
    "providers-verified",
    "provider-commit-started",
    "backup-root-intent",
    "provider-ready-to-move",
    "provider-moved-before-receipt",
    "runtime-write-ready",
    "runtime-candidate-ready",
    "metadata-candidate-ready",
    "backup-root-ready",
    "backup-directory-intent",
    "backup-directory-ready",
    "backup-move-ready",
    "backup-moved",
    "provider-committed",
    "providers-postverified",
    "skill-plan-ready",
    "skill-stage-progress",
    "skill-staged",
    "skill-commit-started",
    "skills-committed",
    "cross-verified",
    "snapshot-promotion-started",
    "snapshot-old-backed-up",
    "snapshot-promoted",
    "receipt-published",
    "receipt-candidate-ready",
    "legacy-verified",
    "legacy-candidate-prepared",
    "legacy-receipt-candidate-ready",
    "legacy-receipt-published",
    "rollback-cleanup-ready",
    "recovery-cleanup-ready",
    "abandoned-private-staging-cleanup-started",
    "abandoned-private-staging",
    "abandoned-provider-verification",
    "cleanup-started",
    "retained-restore-staging",
    "retained-restore-prechecked",
    "retained-restore-committing",
    "retained-restore-cross-verified",
    "retained-restore-receipt-published",
    "retained-restore-rollback-ready",
}


_TRANSACTION_IDENTITY_EXCLUDED_TOP_LEVEL = {
    TRANSACTION_MARKER,
    TRANSACTION_JOURNAL_SECONDARY,
    "cache-view",
    "cache-view-stage",
    "lock-candidate",
    "released-install-lock",
    "runtime-candidate.json",
    "receipt-candidate.json",
    "legacy-receipt-candidate.json",
    "failure-receipt.json",
    "s",
    "skill-stage",
    "identity-metadata",
    "legacy-stage",
    "backup",
    "post-commit-verification",
    "previous-install-candidate",
    "retained-current-snapshot",
    "retained-restore-stage",
}


def _transaction_payload_identity(transaction_root: Path) -> dict[str, Any]:
    if _is_indirect(transaction_root) or not transaction_root.is_dir():
        raise ProviderError("Provider transaction payload root is missing or indirect")
    rows: list[dict[str, Any]] = []
    total = 0
    for current_raw, directories, files in os.walk(transaction_root, topdown=True, followlinks=False):
        current = Path(current_raw)
        relative_current = current.relative_to(transaction_root)
        if relative_current == Path("."):
            kept_directories: list[str] = []
            for name in sorted(directories):
                path = current / name
                if name in _TRANSACTION_IDENTITY_EXCLUDED_TOP_LEVEL:
                    if _is_indirect(path) or not path.is_dir():
                        raise ProviderError(f"Provider transaction excluded subtree is indirect or invalid: {path}")
                    continue
                kept_directories.append(name)
            directories[:] = kept_directories
        else:
            directories.sort()
        for name in directories:
            path = current / name
            if _is_indirect(path) or not path.is_dir():
                raise ProviderError(f"Provider transaction payload contains an indirect or invalid directory: {path}")
            metadata = path.lstat()
            rows.append(
                {
                    "path": path.relative_to(transaction_root).as_posix(),
                    "kind": "directory",
                    "device": int(metadata.st_dev),
                    "inode": int(metadata.st_ino),
                }
            )
        for name in sorted(files):
            path = current / name
            relative = path.relative_to(transaction_root)
            if relative_current == Path(".") and name in _TRANSACTION_IDENTITY_EXCLUDED_TOP_LEVEL:
                if _is_indirect(path) or not path.is_file():
                    raise ProviderError(f"Provider transaction excluded file is indirect or invalid: {path}")
                continue
            if _is_indirect(path) or not path.is_file():
                raise ProviderError(f"Provider transaction payload contains an indirect or special file: {path}")
            file_identity = _provider_cache.regular_file_cleanup_identity(path)
            digest = str(file_identity["sha256"])
            size = int(file_identity["bytes"])
            total += size
            rows.append({
                "path": relative.as_posix(),
                "kind": "file",
                "bytes": size,
                "sha256": digest,
                "device": int(file_identity["device"]),
                "inode": int(file_identity["inode"]),
            })
        if len(rows) > MAX_ARCHIVE_FILES or total > MAX_ARCHIVE_BYTES:
            raise ProviderError("Provider transaction payload exceeds structural limits")
    rows.sort(key=lambda row: (str(row["path"]), str(row["kind"])))
    return {
        "entry_count": len(rows),
        "total_bytes": total,
        "manifest_digest": _canonical_digest(rows),
        "entries": rows,
    }


def _validate_transaction_payload_identity(
    transaction_root: Path,
    marker: dict[str, Any],
) -> None:
    expected = marker.get("transaction_payload_identity")
    if not isinstance(expected, dict) or _transaction_payload_identity(transaction_root) != expected:
        raise ProviderError("Provider transaction payload identity changed; preserved")


def _transaction_payload_cleanup_matches(
    transaction_root: Path,
    expected: dict[str, Any],
) -> bool:
    """Recognize only deterministic continuations of a published cleanup list."""

    rows = expected.get("entries") if isinstance(expected, dict) else None
    if not isinstance(rows, list):
        return False
    allowed_paths: set[str] = set()
    expected_files: dict[str, dict[str, Any]] = {}
    expected_directories: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("path"), str):
            return False
        relative_text = row["path"]
        if row.get("kind") == "file":
            expected_files[relative_text] = row
            logical = Path(relative_text)
            quarantine = logical.with_name(
                _provider_cache.deletion_quarantine_path(
                    Path(logical.name), str(row.get("sha256") or "")
                ).name
            ).as_posix()
            allowed_paths.update({relative_text, quarantine})
        elif row.get("kind") == "directory":
            expected_directories[relative_text] = row
            logical = Path(relative_text)
            token = hashlib.sha256(relative_text.encode("utf-8")).hexdigest()
            quarantine = logical.with_name(f".wuyong-delete-dir-{token}").as_posix()
            allowed_paths.update({relative_text, quarantine})
        else:
            return False
    try:
        for current_raw, directories, files in os.walk(transaction_root, topdown=True, followlinks=False):
            current = Path(current_raw)
            relative_current = current.relative_to(transaction_root)
            if relative_current == Path("."):
                directories[:] = [
                    name for name in directories
                    if name not in _TRANSACTION_IDENTITY_EXCLUDED_TOP_LEVEL
                ]
                files = [name for name in files if name not in _TRANSACTION_IDENTITY_EXCLUDED_TOP_LEVEL]
            for name in directories:
                path = current / name
                relative = path.relative_to(transaction_root).as_posix()
                if _is_indirect(path) or relative not in allowed_paths:
                    return False
            for name in files:
                path = current / name
                relative = path.relative_to(transaction_root).as_posix()
                if _is_indirect(path) or relative not in allowed_paths:
                    return False
                logical_relative = relative
                row = expected_files.get(logical_relative)
                if row is None:
                    for expected_relative, expected_row in expected_files.items():
                        logical = Path(expected_relative)
                        quarantine = logical.with_name(
                            _provider_cache.deletion_quarantine_path(
                                Path(logical.name), str(expected_row.get("sha256") or "")
                            ).name
                        ).as_posix()
                        if relative == quarantine:
                            logical_relative, row = expected_relative, expected_row
                            break
                if row is None:
                    return False
                digest, size = _file_sha256_size(path)
                if digest != row.get("sha256") or size != int(row.get("bytes", -1)):
                    return False
        return True
    except (OSError, ValueError, ProviderError):
        return False


def _validate_transaction_cache_stage(
    transaction_root: Path,
    marker: dict[str, Any],
    lock: dict[str, Any],
    *,
    allow_cleanup_progress: bool = False,
) -> dict[str, Any] | None:
    stage = transaction_root / "cache-view-stage"
    view = transaction_root / "cache-view"
    record = marker.get("cache_materialization")
    if record is None:
        if _lexists(stage) or _lexists(view):
            raise ProviderError("Provider transaction has an unregistered cache materialization payload")
        return None
    expected_fixed = {
        "nonce": str(marker.get("transaction_id") or ""),
        "destination": str(transaction_root / "cache-view"),
        "staging_parent": str(stage),
        "lock_digest": _canonical_digest(lock),
    }
    if (
        not isinstance(record, dict)
        or not set(record).issubset(
            {
                *expected_fixed,
                "cache_root",
                "cache_id",
                "manifest_digest",
                "directory_identities",
                "staging_parent_identity",
                "candidate_directory_identities",
                "candidate_file_identities",
                "file_identities",
            }
        )
        or not {*expected_fixed, "cache_root", "cache_id", "manifest_digest"}.issubset(record)
        or any(record.get(key) != value for key, value in expected_fixed.items())
        or Path(str(record.get("cache_root") or "")).is_absolute() is False
        or str(Path(os.path.abspath(str(record.get("cache_root") or "")))) != str(record.get("cache_root"))
        or not re.fullmatch(r"[0-9a-f]{32}", str(record.get("cache_id") or ""))
        or not re.fullmatch(r"sha256:[0-9a-f]{64}", str(record.get("manifest_digest") or ""))
    ):
        raise ProviderError("Provider transaction cache materialization identity changed")
    state_name = str(marker.get("state") or "")
    raw_directory_identities = record.get("directory_identities")
    directory_identities: dict[str, tuple[int, int]] = {}
    if raw_directory_identities is not None:
        if not isinstance(raw_directory_identities, dict):
            raise ProviderError("Provider transaction cache directory identity map is malformed")
        for relative, values in raw_directory_identities.items():
            if (
                not isinstance(relative, str)
                or not isinstance(values, list)
                or len(values) != 2
                or not all(isinstance(value, int) for value in values)
            ):
                raise ProviderError("Provider transaction cache directory identity row is malformed")
            directory_identities[relative] = (int(values[0]), int(values[1]))
    raw_staging_parent_identity = record.get("staging_parent_identity")
    staging_parent_identity: tuple[int, int] | None = None
    if raw_staging_parent_identity is not None:
        if (
            not isinstance(raw_staging_parent_identity, list)
            or len(raw_staging_parent_identity) != 2
            or not all(isinstance(value, int) for value in raw_staging_parent_identity)
        ):
            raise ProviderError("Provider transaction cache staging-parent identity is malformed")
        staging_parent_identity = (
            int(raw_staging_parent_identity[0]),
            int(raw_staging_parent_identity[1]),
        )
    raw_candidate_identities = record.get("candidate_directory_identities")
    candidate_directory_identities: dict[str, tuple[int, int]] = {}
    if raw_candidate_identities is not None:
        if not isinstance(raw_candidate_identities, dict):
            raise ProviderError("Provider transaction cache candidate directory identities are malformed")
        for relative, values in raw_candidate_identities.items():
            if (
                not isinstance(relative, str)
                or not isinstance(values, list)
                or len(values) != 2
                or not all(isinstance(value, int) for value in values)
            ):
                raise ProviderError("Provider transaction cache candidate directory identity is malformed")
            candidate_directory_identities[relative] = (int(values[0]), int(values[1]))
    raw_candidate_file_identities = record.get("candidate_file_identities")
    candidate_file_identities: dict[str, tuple[int, int]] = {}
    if raw_candidate_file_identities is not None:
        if not isinstance(raw_candidate_file_identities, dict):
            raise ProviderError("Provider transaction cache candidate file identities are malformed")
        for relative, values in raw_candidate_file_identities.items():
            if (
                not isinstance(relative, str)
                or not isinstance(values, list)
                or len(values) != 2
                or not all(isinstance(value, int) for value in values)
            ):
                raise ProviderError("Provider transaction cache candidate file identity is malformed")
            candidate_file_identities[relative] = (int(values[0]), int(values[1]))
    raw_file_identities = record.get("file_identities")
    file_identities: dict[str, tuple[int, int]] = {}
    if raw_file_identities is not None:
        if not isinstance(raw_file_identities, dict):
            raise ProviderError("Provider transaction cache final file identities are malformed")
        for relative, values in raw_file_identities.items():
            if (
                not isinstance(relative, str)
                or not isinstance(values, list)
                or len(values) != 2
                or not all(isinstance(value, int) for value in values)
            ):
                raise ProviderError("Provider transaction cache final file identity is malformed")
            file_identities[relative] = (int(values[0]), int(values[1]))
    stage_exists = _lexists(stage)
    view_exists = _lexists(view)
    cleanup_in_progress = allow_cleanup_progress and state_name == "cleanup-started"
    # Cleanup states do not imply that a private cache view was published.
    # Final-view identities are durably added only after materialization returns.
    unpublished_materialization = state_name == "cache-materialization-started" or (
        state_name in {"rollback-cleanup-ready", "recovery-cleanup-ready", "cleanup-started"}
        and not view_exists
        and "directory_identities" not in record
        and "file_identities" not in record
    )
    if not stage_exists and not view_exists:
        if not unpublished_materialization and not cleanup_in_progress:
            raise ProviderError("Provider transaction cache materialization is missing its final view")
        return {"record": record, "expected_files": {}, "directory_identities": directory_identities}
    try:
        verified_cache = _provider_cache.load_and_verify(Path(record["cache_root"]), lock)
    except _provider_cache.CacheError as exc:
        raise ProviderError(f"Provider transaction cache source cannot be revalidated: {exc}") from exc
    if (
        verified_cache.get("cache_id") != record["cache_id"]
        or verified_cache.get("manifest_digest") != record["manifest_digest"]
    ):
        raise ProviderError("Provider transaction cache source identity changed")
    expected_files = _provider_cache.materialization_expected_files(verified_cache)
    expected_directory_paths = {"."}
    for relative_text in expected_files:
        for parent in Path(relative_text).parents:
            if parent != Path("."):
                expected_directory_paths.add(parent.as_posix())
    if directory_identities and set(directory_identities) != expected_directory_paths:
        raise ProviderError("Provider transaction cache directory identity set is incomplete or expanded")
    if stage_exists:
        if staging_parent_identity is None or "." not in candidate_directory_identities:
            raise ProviderError("Provider transaction cache stage lacks durable directory identities")
        if not _provider_cache.materialization_stage_is_owned(
            stage,
            destination=view,
            nonce=expected_fixed["nonce"],
            lock_digest_value=expected_fixed["lock_digest"],
            expected_files=expected_files,
            expected_staging_parent_identity=staging_parent_identity,
            expected_directory_identities=candidate_directory_identities,
            expected_file_identities=candidate_file_identities,
        ):
            raise ProviderError("Provider transaction cache materialization stage ownership cannot be proven")
    view_is_valid = (
        _provider_cache.materialization_view_is_cleanup_progress(view, expected_files)
        if allow_cleanup_progress
        else _provider_cache.materialization_view_is_exact(view, expected_files)
    )
    if view_exists and not view_is_valid:
        raise ProviderError("Provider transaction final cache materialization view is incomplete or changed")
    if view_exists and directory_identities and not allow_cleanup_progress:
        for relative_text, expected_identity in directory_identities.items():
            directory = view if relative_text == "." else view / Path(relative_text)
            if _is_indirect(directory) or not directory.is_dir() or _path_identity(directory) != expected_identity:
                raise ProviderError("Provider transaction cache directory identity changed")
    if view_exists and file_identities and not allow_cleanup_progress:
        if set(file_identities) != set(expected_files):
            raise ProviderError("Provider transaction cache file identity set is incomplete or expanded")
        for relative_text, expected_identity in file_identities.items():
            file_path = view / Path(relative_text)
            if (
                _is_indirect(file_path)
                or not file_path.is_file()
                or _path_identity(file_path) != expected_identity
            ):
                raise ProviderError("Provider transaction cache file identity changed")
    if unpublished_materialization:
        candidate = stage / expected_fixed["nonce"]
        if view_exists and _lexists(candidate):
            raise ProviderError("Provider transaction has simultaneous staged and final cache views")
        return {
            "record": record,
            "expected_files": expected_files,
            "staging_parent_identity": staging_parent_identity,
            "candidate_directory_identities": candidate_directory_identities,
            "candidate_file_identities": candidate_file_identities,
        }
    if stage_exists or not view_exists:
        raise ProviderError("Provider transaction cache materialization state does not match its final view")
    if state_name != "cache-materialization-started" and (
        not directory_identities
        or set(file_identities) != set(expected_files)
    ):
        raise ProviderError("Provider transaction final cache view lacks durable directory identities")
    return {
        "record": record,
        "expected_files": expected_files,
        "directory_identities": directory_identities,
        "staging_parent_identity": staging_parent_identity,
        "candidate_directory_identities": candidate_directory_identities,
        "candidate_file_identities": candidate_file_identities,
        "file_identities": file_identities,
    }


def _remove_backup_tree_exact(transaction_root: Path, marker: dict[str, Any]) -> None:
    backup_root = transaction_root / "backup"
    if not _lexists(backup_root):
        return
    directory_rows = marker.get("backup_directory_identities")
    claim_rows = marker.get("backup_claims") or []
    if not isinstance(directory_rows, dict) or not isinstance(claim_rows, list):
        raise ProviderError("Provider transaction backup has no durable cleanup inventory")
    seen: set[str] = set()
    for row in claim_rows:
        if not isinstance(row, dict):
            raise ProviderError("Provider transaction backup claim is malformed")
        relative_text = str(row.get("relative") or "")
        relative = Path(relative_text)
        target = backup_root / relative
        if (
            not relative_text
            or relative.is_absolute()
            or any(part in {"", ".", ".."} for part in relative.parts)
            or relative_text in seen
            or Path(str(row.get("backup") or "")) != target
        ):
            raise ProviderError("Provider transaction backup claim path is unsafe or duplicated")
        seen.add(relative_text)
        if not _lexists(target):
            continue
        kind = row.get("kind")
        if kind == "directory":
            identity = row.get("cleanup_identity")
            if not isinstance(identity, dict):
                raise ProviderError("Provider transaction backup directory identity is missing")
            _remove_tree_exact_manifest(target, identity, f"Provider transaction backup {relative_text}")
        elif kind == "file":
            _delete_file_from_durable_identity(target, row, f"Provider transaction backup {relative_text}")
        elif kind == "symlink":
            raise ProviderError("Provider transaction link backup cleanup is deferred safely")
        else:
            raise ProviderError("Provider transaction backup claim kind is invalid")
    for relative_text, raw_identity in sorted(
        directory_rows.items(),
        key=lambda item: len(Path(str(item[0])).parts),
        reverse=True,
    ):
        directory = backup_root if relative_text == "." else backup_root / Path(str(relative_text))
        if not _lexists(directory):
            continue
        if not isinstance(raw_identity, list) or len(raw_identity) != 2:
            raise ProviderError("Provider transaction backup directory identity is malformed")
        if not _provider_cache.delete_plain_directory_if_exact(
            directory,
            expected_identity=(int(raw_identity[0]), int(raw_identity[1])),
            quarantine_token=hashlib.sha256(
                f"backup-directory:{relative_text}".encode("utf-8")
            ).hexdigest(),
        ):
            raise ProviderError(f"Provider transaction backup directory changed: {directory}")


def _prevalidate_backup_tree_exact(transaction_root: Path, marker: dict[str, Any]) -> None:
    """Validate the complete durable backup inventory without modifying it."""

    backup_root = transaction_root / "backup"
    if not _lexists(backup_root):
        return
    directory_rows = marker.get("backup_directory_identities")
    claim_rows = marker.get("backup_claims") or []
    if not isinstance(directory_rows, dict) or not isinstance(claim_rows, list):
        raise ProviderError("Provider transaction backup has no durable cleanup inventory")
    allowed: set[str] = set()
    for relative_text, raw_identity in directory_rows.items():
        if (
            not isinstance(relative_text, str)
            or not isinstance(raw_identity, list)
            or len(raw_identity) != 2
            or not all(isinstance(value, int) for value in raw_identity)
        ):
            raise ProviderError("Provider transaction backup directory identity is malformed")
        relative = Path(relative_text)
        if relative_text != "." and (
            relative.is_absolute() or any(part in {"", ".", ".."} for part in relative.parts)
        ):
            raise ProviderError("Provider transaction backup directory path is unsafe")
        directory = backup_root if relative_text == "." else backup_root / relative
        allowed.add("." if relative_text == "." else relative.as_posix())
        if (
            not _lexists(directory)
            or _is_indirect(directory)
            or not directory.is_dir()
            or _path_identity(directory) != (int(raw_identity[0]), int(raw_identity[1]))
        ):
            raise ProviderError(f"Provider transaction backup directory changed: {directory}")
    seen: set[str] = set()
    for row in claim_rows:
        if not isinstance(row, dict):
            raise ProviderError("Provider transaction backup claim is malformed")
        relative_text = str(row.get("relative") or "")
        relative = Path(relative_text)
        target = backup_root / relative
        if (
            not relative_text
            or relative.is_absolute()
            or any(part in {"", ".", ".."} for part in relative.parts)
            or relative_text in seen
            or Path(str(row.get("backup") or "")) != target
        ):
            raise ProviderError("Provider transaction backup claim path is unsafe or duplicated")
        seen.add(relative_text)
        allowed.add(relative.as_posix())
        if not _lexists(target):
            continue
        kind = row.get("kind")
        if kind == "directory":
            identity = row.get("cleanup_identity")
            if not isinstance(identity, dict) or _tree_cleanup_identity(target) != identity:
                raise ProviderError(f"Provider transaction backup directory changed: {relative_text}")
            identity_entries = identity.get("entries")
            if not isinstance(identity_entries, list):
                raise ProviderError("Provider transaction backup directory identity has no entry list")
            for entry in identity_entries:
                if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                    raise ProviderError("Provider transaction backup directory identity row is malformed")
                allowed.add((relative / Path(entry["path"])).as_posix())
        elif kind == "file":
            expected = {key: row.get(key) for key in ("bytes", "sha256", "device", "inode")}
            if _provider_cache.regular_file_cleanup_identity(target) != expected:
                raise ProviderError(f"Provider transaction backup file changed: {relative_text}")
        elif kind == "symlink":
            metadata = target.lstat()
            if (
                not target.is_symlink()
                or (int(metadata.st_dev), int(metadata.st_ino))
                != (int(row.get("device", -1)), int(row.get("inode", -1)))
                or os.readlink(target) != str(row.get("link_target") or "")
            ):
                raise ProviderError(f"Provider transaction backup link changed: {relative_text}")
        else:
            raise ProviderError("Provider transaction backup claim kind is invalid")
    for current_raw, directories, files in os.walk(backup_root, topdown=True, followlinks=False):
        current = Path(current_raw)
        if _is_indirect(current) or not current.is_dir():
            raise ProviderError("Provider transaction backup contains an indirect directory")
        for name in [*directories, *files]:
            path = current / name
            relative_text = path.relative_to(backup_root).as_posix()
            if relative_text not in allowed:
                raise ProviderError(
                    f"Provider transaction backup contains an unregistered entry: {relative_text}"
                )


def _skill_stage_residual_cleanup_identity(
    transaction_root: Path, marker: dict[str, Any]
) -> dict[str, Any]:
    """Project only whole registered Skill claims out of the durable stage tree.

    A commit or rollback can leave a claimed candidate absent. Its former
    contents are not adopted from the live tree: the immutable claim must
    match the corresponding subtree of the original cleanup manifest.
    Existing candidates, the migration plan and every residual object still
    require the complete byte and filesystem identity recorded before commit.
    Visible old/new targets are independently prevalidated by recovery.
    """
    expected = marker.get("skill_stage_cleanup_identity")
    if not isinstance(expected, dict):
        raise ProviderError("Provider transaction Skill stage has no durable cleanup identity")
    if marker.get("state") not in {
        "skill-commit-started", "skills-committed", "cross-verified",
        "snapshot-promotion-started", "snapshot-old-backed-up", "snapshot-promoted",
        "receipt-candidate-ready", "receipt-published", "rollback-cleanup-ready",
        "recovery-cleanup-ready", "cleanup-started",
    }:
        return expected
    _validate_cleanup_manifest(expected, "Provider transaction Skill stage cleanup")

    claims = marker.get("skill_claims", [])
    if not isinstance(claims, list):
        raise ProviderError("Provider transaction Skill stage claims are malformed")
    names: set[str] = set()
    target_root = Path(str(marker.get("target_root") or ""))
    if not target_root.is_absolute():
        raise ProviderError("Provider transaction Skill stage target root is invalid")
    for claim in claims:
        name = claim.get("name") if isinstance(claim, dict) else None
        if (
            not isinstance(name, str) or not name.startswith("wuyong-")
            or Path(name).name != name or name in names
            or Path(str(claim.get("target") or "")) != target_root / name
            or claim.get("kind") not in {"copy-transaction", "copy-fallback-transaction"}
        ):
            raise ProviderError("Provider transaction Skill stage claim is outside its fixed target")
        names.add(name)
        root_row = _cleanup_manifest_entry(expected, name, "directory")
        prefix = name + "/"
        rows = [
            {**row, "path": str(row["path"])[len(prefix):]}
            for row in expected["entries"]
            if isinstance(row, dict) and str(row.get("path") or "").startswith(prefix)
        ]
        subtree = {
            "root_identity": [int(root_row["device"]), int(root_row["inode"])],
            "entry_count": len(rows),
            "total_bytes": sum(int(row.get("bytes", 0)) for row in rows if row.get("kind") == "file"),
            "manifest_digest": _canonical_digest(rows),
            "entries": rows,
        }
        if claim.get("cleanup_identity") != subtree:
            raise ProviderError("Provider transaction Skill stage claim differs from its durable subtree")
        if not _lexists(transaction_root / "skill-stage" / name):
            expected = _cleanup_identity_without_subtree(expected, name)
    return expected


def _prevalidate_transaction_tree_exact(
    transaction_root: Path,
    marker: dict[str, Any],
    lock: dict[str, Any],
    *,
    allow_cleanup_progress: bool = False,
    allow_interrupted_legacy_output: bool = False,
    recovery_snapshot_skills: list[dict[str, str]] | None = None,
) -> None:
    """Read-only proof for every transaction subtree that cleanup may touch."""

    cache = _validate_transaction_cache_stage(
        transaction_root,
        marker,
        lock,
        allow_cleanup_progress=allow_cleanup_progress,
    )
    if allow_cleanup_progress:
        if not _transaction_payload_cleanup_matches(
            transaction_root,
            marker.get("transaction_payload_identity"),
        ):
            raise ProviderError("Provider transaction cleanup progress changed; preserved")
    else:
        _validate_transaction_payload_identity(transaction_root, marker)

    provider_stage = transaction_root / "s"
    if _lexists(provider_stage):
        claims = marker.get("provider_claims")
        if not isinstance(claims, list):
            raise ProviderError("Provider transaction has no durable staged Provider claims")
        claim_map = {
            str(row.get("provider_id") or ""): row
            for row in claims
            if isinstance(row, dict) and row.get("provider_id")
        }
        if len(claim_map) != len(claims):
            raise ProviderError("Provider transaction staged Provider claims are duplicated")
        expected_stage_names: set[str] = set()
        for provider_id, row in claim_map.items():
            stage_directory = str(row.get("stage_directory") or "")
            cleanup_identity = row.get("stage_cleanup_identity")
            if (
                not stage_directory
                or Path(stage_directory).name != stage_directory
                or not isinstance(cleanup_identity, dict)
            ):
                raise ProviderError("Provider transaction staged Provider cleanup identity is malformed")
            staged_path = provider_stage / stage_directory
            if _lexists(staged_path):
                expected_stage_names.add(stage_directory)
                if _tree_cleanup_identity(staged_path) != cleanup_identity:
                    raise ProviderError(f"staged Provider changed before cleanup: {provider_id}")
        if {child.name for child in provider_stage.iterdir()} != expected_stage_names:
            raise ProviderError("Provider staging contains unknown residual entries; preserved")
        raw_root_identity = marker.get("provider_stage_root_identity")
        if (
            not isinstance(raw_root_identity, list)
            or len(raw_root_identity) != 2
            or _is_indirect(provider_stage)
            or not provider_stage.is_dir()
            or _path_identity(provider_stage)
            != (int(raw_root_identity[0]), int(raw_root_identity[1]))
        ):
            raise ProviderError("Provider staging root changed before cleanup; preserved")

    for name, identity_field, label in (
        ("skill-stage", "skill_stage_cleanup_identity", "staged public Skills"),
        ("identity-metadata", "metadata_target_cleanup_identity", "Provider identity metadata candidate"),
        ("post-commit-verification", "post_commit_cleanup_identity", "Provider post-commit verification state"),
        ("previous-install-candidate", "previous_snapshot_cleanup_identity", "Provider previous snapshot candidate"),
        ("retained-current-snapshot", "retained_current_snapshot_cleanup_identity", "retained current snapshot"),
        ("retained-restore-stage", "retained_restore_stage_cleanup_identity", "retained restore stage"),
    ):
        path = transaction_root / name
        if _lexists(path):
            expected = (
                _skill_stage_residual_cleanup_identity(transaction_root, marker)
                if name == "skill-stage" else marker.get(identity_field)
            )
            if name == "previous-install-candidate" and recovery_snapshot_skills is not None:
                _restored_sources, expected = _previous_snapshot_recovery_identity(
                    path, Path(str(marker.get("target_root") or "")), expected, recovery_snapshot_skills,
                )
            if not isinstance(expected, dict) or _tree_cleanup_identity(path) != expected:
                raise ProviderError(f"{label} changed before cleanup; preserved")

    if cache is not None:
        # The cache validator above proves the complete final/staged view,
        # including every durable file and directory identity.
        pass

    for candidate_name, identity_field in (
        ("runtime-candidate.json", "runtime_target_identity"),
        ("receipt-candidate.json", "receipt_target_identity"),
        ("legacy-receipt-candidate.json", "legacy_receipt_target_identity"),
        ("failure-receipt.json", "failure_receipt_identity"),
    ):
        candidate = transaction_root / candidate_name
        if _lexists(candidate):
            expected = marker.get(identity_field)
            if (
                not isinstance(expected, dict)
                or _provider_cache.regular_file_cleanup_identity(candidate) != expected
            ):
                raise ProviderError(f"Provider transaction {candidate_name} changed before cleanup")

    legacy_stage = transaction_root / "legacy-stage"
    if _lexists(legacy_stage):
        active_stage = marker.get("legacy_stage_active")
        provider_identities = marker.get("legacy_stage_provider_identities")
        if not isinstance(provider_identities, dict):
            raise ProviderError("legacy Provider staging directory identities are missing")
        expected_children = set(provider_identities)
        if {child.name for child in legacy_stage.iterdir()} != expected_children:
            raise ProviderError("legacy Provider staging contains unknown residual entries; preserved")
        for provider_id, raw_identity in provider_identities.items():
            path = legacy_stage / str(provider_id)
            if (
                not isinstance(provider_id, str)
                or Path(provider_id).name != provider_id
                or not isinstance(raw_identity, list)
                or len(raw_identity) != 2
                or _is_indirect(path)
                or not path.is_dir()
                or _path_identity(path) != (int(raw_identity[0]), int(raw_identity[1]))
            ):
                raise ProviderError(f"legacy Provider staging directory changed: {provider_id}")
            if isinstance(active_stage, dict) and active_stage.get("provider_id") == provider_id:
                expected = active_stage.get("cleanup_identity")
                if not isinstance(expected, dict):
                    raise ProviderError(f"legacy Provider private staging identity is malformed: {provider_id}")
                if not allow_interrupted_legacy_output and _tree_cleanup_identity(path) != expected:
                    raise ProviderError(f"legacy Provider private staging changed: {provider_id}")
            elif any(path.iterdir()):
                raise ProviderError(f"legacy Provider staging directory contains unknown data: {provider_id}")
        raw_root_identity = marker.get("legacy_stage_root_identity")
        if (
            not isinstance(raw_root_identity, list)
            or len(raw_root_identity) != 2
            or _is_indirect(legacy_stage)
            or not legacy_stage.is_dir()
            or _path_identity(legacy_stage)
            != (int(raw_root_identity[0]), int(raw_root_identity[1]))
        ):
            raise ProviderError("legacy Provider staging root changed before cleanup; preserved")

    _prevalidate_backup_tree_exact(transaction_root, marker)

    contract_record = marker.get("contract_activation")
    if isinstance(contract_record, dict):
        contract_root = Path(str(contract_record.get("contract_root") or ""))
        contract_identity = marker.get("contract_activation_cleanup_identity")
        if _lexists(contract_root):
            if not isinstance(contract_identity, dict) or _tree_cleanup_identity(contract_root) != contract_identity:
                raise ProviderError("repository contract activation stage changed; preserved")
        elif contract_record.get("phase") != "rolled-back":
            raise ProviderError("repository contract activation stage is missing before cleanup")

    released = transaction_root / "released-install-lock"
    if _lexists(released):
        _released_lock_owner(
            released,
            transaction_id=str(marker.get("transaction_id") or ""),
            lock_nonce=str(marker.get("lock_nonce") or ""),
            transaction_root=transaction_root,
        )
        raw_identity = marker.get("lock_root_identity")
        if (
            not isinstance(raw_identity, list)
            or len(raw_identity) != 2
            or _path_identity(released) != (int(raw_identity[0]), int(raw_identity[1]))
        ):
            raise ProviderError("Provider transaction released lock directory changed; preserved")


def _transaction_cleanup_paths(managed_root: Path, transaction_id: str) -> tuple[Path, Path, Path]:
    if not re.fullmatch(r"[0-9a-f]{32}", transaction_id):
        raise ProviderError("Provider transaction cleanup identity is malformed")
    cleanup_root = managed_root / f"{TRANSACTION_CLEANUP_ROOT_PREFIX}{transaction_id[:12]}"
    intent = managed_root / f"{TRANSACTION_CLEANUP_INTENT_PREFIX}{transaction_id}.json"
    completed = managed_root / f"{TRANSACTION_CLEANUP_INTENT_PREFIX}{transaction_id}.complete.json"
    return cleanup_root, intent, completed


def _transaction_cleanup_warning_path(managed_root: Path, transaction_id: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", transaction_id):
        raise ProviderError("Provider transaction cleanup identity is malformed")
    return managed_root / f"{TRANSACTION_CLEANUP_INTENT_PREFIX}{transaction_id}.warning.json"


def _expected_transaction_cleanup_receipt(
    managed_root: Path,
    transaction_id: str,
) -> dict[str, str]:
    _cleanup_root, intent_path, result_path = _transaction_cleanup_paths(
        managed_root,
        transaction_id,
    )
    return {
        "status": "pending-after-commit",
        "durable_intent": str(intent_path),
        "durable_result": str(result_path),
        "durable_warning": str(_transaction_cleanup_warning_path(managed_root, transaction_id)),
    }


def _prepare_transaction_cleanup_claim(
    transaction_root: Path,
    marker: dict[str, Any],
) -> tuple[Path, Path, Path]:
    """Publish cleanup diagnostics, then remove the canonical transaction name.

    The transaction journals remain inside the claimed directory.  Therefore
    an interruption while deleting either slot cannot leave an unowned object
    at the canonical transaction path.  A final empty cleanup directory is
    harmless and is preserved unless a surviving journal still proves it.
    """

    transaction_id = str(marker.get("transaction_id") or "")
    cleanup_root, intent_path, completed_path = _transaction_cleanup_paths(
        transaction_root.parent,
        transaction_id,
    )
    root_identity_row = marker.get("transaction_root_identity")
    if (
        not isinstance(root_identity_row, list)
        or len(root_identity_row) != 2
        or not all(isinstance(value, int) for value in root_identity_row)
    ):
        raise ProviderError("Provider transaction root has no durable cleanup identity")
    root_identity = (int(root_identity_row[0]), int(root_identity_row[1]))
    intent_payload = {
        "schema_version": "wuyong-provider-transaction-cleanup-intent/v1",
        "transaction_id": transaction_id,
        "target_root": str(marker.get("target_root") or ""),
        "transaction_root": str(Path(os.path.abspath(transaction_root))),
        "cleanup_root": str(Path(os.path.abspath(cleanup_root))),
        "cleanup_root_identity": [root_identity[0], root_identity[1]],
        "status": "pending",
        "created_at": _utc_now(),
    }
    if _lexists(intent_path):
        if _is_indirect(intent_path) or not intent_path.is_file():
            raise ProviderError("Provider transaction cleanup intent is indirect or invalid")
        observed = _load_json_file(intent_path, "Provider transaction cleanup intent")
        for field in (
            "schema_version",
            "transaction_id",
            "target_root",
            "transaction_root",
            "cleanup_root",
            "cleanup_root_identity",
            "status",
        ):
            if observed.get(field) != intent_payload.get(field):
                raise ProviderError("Provider transaction cleanup intent identity changed")
    else:
        _write_json_atomic_new(intent_path, intent_payload)
    if _lexists(completed_path):
        raise ProviderError("Provider transaction cleanup completion already exists unexpectedly")
    if _lexists(cleanup_root):
        raise ProviderError("Provider transaction cleanup target already exists")
    try:
        _provider_cache.claim_path_no_replace(
            transaction_root,
            cleanup_root,
            expected_source_identity=root_identity,
        )
    except (OSError, _provider_cache.CacheError) as exc:
        raise ProviderError(f"Provider transaction cleanup claim failed safely: {exc}") from exc
    _test_pause_point("transaction-cleanup-root-claimed")
    return cleanup_root, intent_path, completed_path


def _finalize_claimed_transaction_cleanup(
    cleanup_root: Path,
    marker: dict[str, Any],
    *,
    intent_path: Path,
    completed_path: Path,
) -> None:
    """Delete fixed journal slots from an already claimed cleanup directory."""

    transaction_id = str(marker.get("transaction_id") or "")
    expected_cleanup_root, expected_intent, expected_completed = _transaction_cleanup_paths(
        cleanup_root.parent,
        transaction_id,
    )
    if (
        cleanup_root != expected_cleanup_root
        or intent_path != expected_intent
        or completed_path != expected_completed
    ):
        raise ProviderError("Provider transaction cleanup paths are not canonical")
    journal_names = {TRANSACTION_MARKER, TRANSACTION_JOURNAL_SECONDARY}
    observed_journal_names = {child.name for child in cleanup_root.iterdir()}
    active_slot_name = str(marker.get("_journal_slot") or "")
    if active_slot_name not in journal_names:
        raise ProviderError("Provider transaction cleanup active journal slot is invalid")
    allowed_journal_sets = {frozenset(journal_names), frozenset({active_slot_name})}
    if frozenset(observed_journal_names) not in allowed_journal_sets:
        raise ProviderError("Provider transaction cleanup found unknown residual entries; preserved")
    expected_marker = dict(marker)
    expected_marker.pop("_journal_slot", None)
    expected_marker_raw = (
        json.dumps(expected_marker, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    slot_identities = _journal_slot_identity_map(marker)
    inactive_slot_name = (
        TRANSACTION_JOURNAL_SECONDARY
        if active_slot_name == TRANSACTION_MARKER
        else TRANSACTION_MARKER
    )
    predecessor = marker.get("previous_journal")
    if (
        not isinstance(predecessor, dict)
        or predecessor.get("slot") != inactive_slot_name
        or int(predecessor.get("generation", -1)) != int(marker.get("journal_generation", -1)) - 1
    ):
        raise ProviderError("Provider transaction cleanup journal predecessor is invalid")
    for slot_name in (inactive_slot_name, active_slot_name):
        slot_path = cleanup_root / slot_name
        slot_identity = slot_identities[slot_name]
        if not _lexists(slot_path):
            if slot_name == inactive_slot_name:
                continue
            raise ProviderError("Provider transaction journal disappeared before exact deletion; preserved")
        expected_slot_bytes = (
            int(predecessor.get("bytes", -1)) if slot_name == inactive_slot_name else len(expected_marker_raw)
        )
        expected_slot_sha256 = (
            str(predecessor.get("sha256") or "")
            if slot_name == inactive_slot_name
            else hashlib.sha256(expected_marker_raw).hexdigest()
        )
        if not _provider_cache.delete_regular_file_if_exact(
            slot_path,
            expected_bytes=expected_slot_bytes,
            expected_sha256=expected_slot_sha256,
            expected_identity=slot_identity,
        ):
            raise ProviderError("Provider transaction journal changed during exact deletion; preserved")
        _test_pause_point(
            "transaction-cleanup-inactive-journal-removed"
            if slot_name == inactive_slot_name
            else "transaction-cleanup-active-journal-removed"
        )
    root_identity_row = marker.get("transaction_root_identity")
    root_identity = (int(root_identity_row[0]), int(root_identity_row[1]))
    if not _provider_cache.delete_plain_directory_if_exact(
        cleanup_root,
        expected_identity=root_identity,
        quarantine_token=hashlib.sha256(str(cleanup_root).encode("utf-8")).hexdigest(),
    ):
        raise ProviderError("Provider transaction cleanup root identity changed; preserved")
    _test_pause_point("transaction-cleanup-root-removed")
    completion = {
        "schema_version": "wuyong-provider-transaction-cleanup-result/v1",
        "transaction_id": transaction_id,
        "target_root": str(marker.get("target_root") or ""),
        "cleanup_intent": str(intent_path),
        "status": "complete",
        "completed_at": _utc_now(),
    }
    if not _lexists(completed_path):
        _write_json_atomic_new(completed_path, completion)


def _remove_transaction_tree_exact(
    transaction_root: Path,
    marker: dict[str, Any],
    lock: dict[str, Any],
) -> None:
    """Delete only the exact payload durably recorded before cleanup.

    No recursive delete receives an unenumerated descendant.  If a known
    path changes or an unknown path appears, an exact unlink/rmdir fails and
    the remaining journal is preserved for diagnosis/recovery.
    """

    marker_path = transaction_root / TRANSACTION_MARKER
    active_slot_name = str(marker.get("_journal_slot") or "")
    if active_slot_name not in {TRANSACTION_MARKER, TRANSACTION_JOURNAL_SECONDARY}:
        raise ProviderError("Provider transaction cleanup journal slot is invalid")
    active_slot_path = transaction_root / active_slot_name
    expected_marker = dict(marker)
    expected_marker.pop("_journal_slot", None)
    expected_marker_raw = (
        json.dumps(expected_marker, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode("utf-8")
    if (
        _is_indirect(active_slot_path)
        or not active_slot_path.is_file()
        or active_slot_path.stat().st_size != len(expected_marker_raw)
        or _file_sha256(active_slot_path) != hashlib.sha256(expected_marker_raw).hexdigest()
    ):
        raise ProviderError("Provider transaction cleanup journal differs from its durable value; preserved")
    cleanup_in_progress = marker.get("state") == "cleanup-started"
    cache = _validate_transaction_cache_stage(
        transaction_root,
        marker,
        lock,
        allow_cleanup_progress=cleanup_in_progress,
    )
    if cleanup_in_progress:
        if not _transaction_payload_cleanup_matches(
            transaction_root,
            marker.get("transaction_payload_identity"),
        ):
            raise ProviderError("Provider transaction cleanup progress changed; preserved")
    else:
        _validate_transaction_payload_identity(transaction_root, marker)
        marker = dict(marker)
        marker["state"] = "cleanup-started"
        marker["updated_at"] = _utc_now()
        _write_json_atomic_replace(transaction_root / TRANSACTION_MARKER, marker)
        marker = _load_transaction_journal(marker_path, "Provider transaction cleanup journal")
    identity = marker.get("transaction_payload_identity")
    entries = identity.get("entries") if isinstance(identity, dict) else None
    if not isinstance(entries, list) or len(entries) != int(identity.get("entry_count", -1)):
        raise ProviderError("Provider transaction cleanup identity has no exact entry list")
    file_rows: list[dict[str, Any]] = []
    directory_rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for row in entries:
        if not isinstance(row, dict):
            raise ProviderError("Provider transaction cleanup identity row is malformed")
        relative_text = str(row.get("path") or "")
        relative = Path(relative_text)
        if (
            not relative_text
            or relative.is_absolute()
            or any(part in {"", ".", ".."} for part in relative.parts)
            or relative.parts[0] in _TRANSACTION_IDENTITY_EXCLUDED_TOP_LEVEL
            or relative_text in seen
        ):
            raise ProviderError("Provider transaction cleanup identity path is unsafe or duplicated")
        seen.add(relative_text)
        if row.get("kind") == "file":
            file_rows.append(row)
        elif row.get("kind") == "directory":
            directory_rows.append(row)
        else:
            raise ProviderError("Provider transaction cleanup identity kind is invalid")

    for row in sorted(file_rows, key=lambda value: str(value["path"])):
        path = transaction_root / Path(str(row["path"]))
        quarantine = _provider_cache.deletion_quarantine_path(path, str(row.get("sha256") or ""))
        if not _lexists(path) and not _lexists(quarantine):
            if cleanup_in_progress:
                continue
            raise ProviderError(f"Provider transaction cleanup file changed; preserved: {path}")
        if _lexists(path) and (_is_indirect(path) or not path.is_file()):
            raise ProviderError(f"Provider transaction cleanup file changed; preserved: {path}")
        if not _provider_cache.delete_regular_file_if_exact(
            path,
            expected_sha256=str(row.get("sha256") or ""),
            expected_bytes=int(row.get("bytes", -1)),
            expected_identity=(int(row.get("device", -1)), int(row.get("inode", -1))),
        ):
            raise ProviderError(f"Provider transaction cleanup file identity changed; preserved: {path}")
    for row in sorted(directory_rows, key=lambda value: len(Path(str(value["path"])).parts), reverse=True):
        path = transaction_root / Path(str(row["path"]))
        token = hashlib.sha256(str(row["path"]).encode("utf-8")).hexdigest()
        quarantine = _provider_cache.directory_deletion_quarantine_path(path, token)
        if not _lexists(path) and not _lexists(quarantine):
            if cleanup_in_progress:
                continue
            raise ProviderError(f"Provider transaction cleanup directory changed; preserved: {path}")
        if _lexists(path) and (_is_indirect(path) or not path.is_dir()):
            raise ProviderError(f"Provider transaction cleanup directory changed; preserved: {path}")
        if not _provider_cache.delete_plain_directory_if_exact(
            path,
            expected_identity=(int(row.get("device", -1)), int(row.get("inode", -1))),
            quarantine_token=token,
        ):
            raise ProviderError(f"Provider transaction cleanup directory identity changed; preserved: {path}")

    provider_stage = transaction_root / "s"
    if _lexists(provider_stage):
        claims = marker.get("provider_claims")
        if not isinstance(claims, list):
            raise ProviderError("Provider transaction has no durable staged Provider claims")
        claim_map = {
            str(row.get("provider_id") or ""): row
            for row in claims
            if isinstance(row, dict) and row.get("provider_id")
        }
        if len(claim_map) != len(claims):
            raise ProviderError("Provider transaction staged Provider claims are duplicated")
        for provider_id, row in claim_map.items():
            stage_directory = str(row.get("stage_directory") or "")
            cleanup_identity = row.get("stage_cleanup_identity")
            if (
                not stage_directory
                or Path(stage_directory).name != stage_directory
                or not isinstance(cleanup_identity, dict)
            ):
                raise ProviderError("Provider transaction staged Provider cleanup identity is malformed")
            staged_path = provider_stage / stage_directory
            if _lexists(staged_path):
                _remove_tree_exact_manifest(
                    staged_path,
                    cleanup_identity,
                    f"staged Provider {provider_id}",
                )
        remaining = list(provider_stage.iterdir())
        if remaining:
            raise ProviderError("Provider staging contains unknown residual entries; preserved")
        provider_stage_identity = marker.get("provider_stage_root_identity")
        if (
            not isinstance(provider_stage_identity, list)
            or len(provider_stage_identity) != 2
            or not all(isinstance(value, int) for value in provider_stage_identity)
            or not _provider_cache.delete_plain_directory_if_exact(
                provider_stage,
                expected_identity=(int(provider_stage_identity[0]), int(provider_stage_identity[1])),
                quarantine_token=hashlib.sha256(b"provider-stage-root").hexdigest(),
            )
        ):
            raise ProviderError("Provider staging root changed before cleanup; preserved")

    skill_stage = transaction_root / "skill-stage"
    if _lexists(skill_stage):
        skill_cleanup = marker.get("skill_stage_cleanup_identity")
        if not isinstance(skill_cleanup, dict):
            raise ProviderError("Provider transaction Skill stage has no durable cleanup identity")
        _remove_tree_exact_manifest(skill_stage, skill_cleanup, "staged public Skills")

    if cache is not None:
        record = cache["record"]
        expected_files = cache["expected_files"]
        directory_identities = cache.get("directory_identities") or {}
        view = transaction_root / "cache-view"
        stage = transaction_root / "cache-view-stage"
        if _lexists(view) and not _provider_cache.remove_materialization_view_if_exact(
            view,
            expected_files,
            directory_identities,
            cache.get("file_identities") or {},
        ):
            raise ProviderError("Provider transaction final cache view changed during cleanup; preserved")
        if _lexists(stage) and not _provider_cache.remove_materialization_stage_if_owned(
            stage,
            destination=view,
            nonce=str(record["nonce"]),
            lock_digest_value=str(record["lock_digest"]),
            expected_files=expected_files,
            expected_staging_parent_identity=cache.get("staging_parent_identity"),
            expected_directory_identities=cache.get("candidate_directory_identities") or {},
            expected_file_identities=cache.get("candidate_file_identities") or {},
        ):
            raise ProviderError("Provider transaction cache stage changed during cleanup; preserved")

    for candidate_name, identity_field in (
        ("runtime-candidate.json", "runtime_target_identity"),
        ("receipt-candidate.json", "receipt_target_identity"),
        ("legacy-receipt-candidate.json", "legacy_receipt_target_identity"),
        ("failure-receipt.json", "failure_receipt_identity"),
    ):
        candidate = transaction_root / candidate_name
        if not _lexists(candidate):
            continue
        identity_row = marker.get(identity_field)
        if not isinstance(identity_row, dict):
            raise ProviderError(f"Provider transaction {candidate_name} has no durable identity; preserved")
        _delete_file_from_durable_identity(candidate, identity_row, f"Provider transaction {candidate_name}")

    metadata_candidate = transaction_root / "identity-metadata"
    if _lexists(metadata_candidate):
        metadata_identity = marker.get("metadata_target_cleanup_identity")
        if not isinstance(metadata_identity, dict):
            raise ProviderError("Provider transaction identity metadata candidate has no durable identity")
        _remove_tree_exact_manifest(
            metadata_candidate,
            metadata_identity,
            "Provider identity metadata candidate",
        )

    post_verify = transaction_root / "post-commit-verification"
    if _lexists(post_verify):
        post_identity = marker.get("post_commit_cleanup_identity")
        if not isinstance(post_identity, dict):
            raise ProviderError("Provider post-commit verification state has no durable identity")
        _remove_tree_exact_manifest(post_verify, post_identity, "Provider post-commit verification state")

    snapshot_candidate = transaction_root / "previous-install-candidate"
    if _lexists(snapshot_candidate):
        snapshot_identity = marker.get("previous_snapshot_cleanup_identity")
        if not isinstance(snapshot_identity, dict):
            raise ProviderError("Provider previous snapshot candidate has no durable identity")
        _remove_tree_exact_manifest(
            snapshot_candidate,
            snapshot_identity,
            "Provider previous snapshot candidate",
        )

    for name, identity_field, label in (
        ("retained-current-snapshot", "retained_current_snapshot_cleanup_identity", "retained current snapshot"),
        ("retained-restore-stage", "retained_restore_stage_cleanup_identity", "retained restore stage"),
    ):
        retained_path = transaction_root / name
        if _lexists(retained_path):
            retained_identity = marker.get(identity_field)
            if not isinstance(retained_identity, dict):
                raise ProviderError(f"Provider transaction {label} has no durable identity")
            _remove_tree_exact_manifest(retained_path, retained_identity, label)

    legacy_stage = transaction_root / "legacy-stage"
    if _lexists(legacy_stage):
        active_stage = marker.get("legacy_stage_active")
        provider_stage_identities = marker.get("legacy_stage_provider_identities")
        if not isinstance(provider_stage_identities, dict):
            raise ProviderError("legacy Provider staging directory identities are missing")
        if isinstance(active_stage, dict):
            provider_id = str(active_stage.get("provider_id") or "")
            expected_path = legacy_stage / provider_id
            cleanup_identity = active_stage.get("cleanup_identity")
            if (
                not provider_id
                or Path(provider_id).name != provider_id
                or Path(str(active_stage.get("path") or "")) != expected_path
                or not isinstance(cleanup_identity, dict)
            ):
                raise ProviderError("legacy Provider staging cleanup record is malformed")
            if _lexists(expected_path):
                _remove_tree_exact_manifest(
                    expected_path,
                    cleanup_identity,
                    f"legacy Provider private staging {provider_id}",
                )
        for provider_id, raw_identity in sorted(provider_stage_identities.items()):
            remaining = legacy_stage / str(provider_id)
            if not _lexists(remaining):
                continue
            if (
                not isinstance(provider_id, str)
                or Path(provider_id).name != provider_id
                or not isinstance(raw_identity, list)
                or len(raw_identity) != 2
                or any(remaining.iterdir())
                or not _provider_cache.delete_plain_directory_if_exact(
                    remaining,
                    expected_identity=(int(raw_identity[0]), int(raw_identity[1])),
                    quarantine_token=hashlib.sha256(
                        f"legacy-stage-{provider_id}".encode("utf-8")
                    ).hexdigest(),
                )
            ):
                raise ProviderError(f"legacy Provider staging directory changed: {provider_id}")
        if any(legacy_stage.iterdir()):
            raise ProviderError("legacy Provider staging contains unknown residual entries; preserved")
        root_identity = marker.get("legacy_stage_root_identity")
        if (
            not isinstance(root_identity, list)
            or len(root_identity) != 2
            or not _provider_cache.delete_plain_directory_if_exact(
                legacy_stage,
                expected_identity=(int(root_identity[0]), int(root_identity[1])),
                quarantine_token=hashlib.sha256(b"legacy-stage-root").hexdigest(),
            )
        ):
            raise ProviderError("legacy Provider staging root changed before cleanup; preserved")

    _remove_backup_tree_exact(transaction_root, marker)

    contract_record = marker.get("contract_activation")
    if isinstance(contract_record, dict):
        contract_root = Path(str(contract_record.get("contract_root") or ""))
        contract_identity = marker.get("contract_activation_cleanup_identity")
        if _lexists(contract_root):
            if not isinstance(contract_identity, dict):
                raise ProviderError("repository contract activation stage has no durable cleanup identity")
            _remove_tree_exact_manifest(contract_root, contract_identity, "repository contract activation stage")
        elif contract_record.get("phase") != "rolled-back":
            raise ProviderError("repository contract activation stage disappeared before cleanup")

    released = transaction_root / "released-install-lock"
    if _lexists(released):
        released_payload = _released_lock_owner(
            released,
            transaction_id=str(marker.get("transaction_id") or ""),
            lock_nonce=str(marker.get("lock_nonce") or ""),
            transaction_root=transaction_root,
        )
        owner = released / TRANSACTION_OWNER
        owner_raw = (
            json.dumps(released_payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        ).encode("utf-8")
        owner_digest = hashlib.sha256(owner_raw).hexdigest()
        owner_bytes = len(owner_raw)
        owner_identity = marker.get("lock_owner_file_identity")
        if not isinstance(owner_identity, dict):
            raise ProviderError("Provider transaction released lock owner has no durable file identity")
        if not _provider_cache.delete_regular_file_if_exact(
            owner,
            expected_bytes=owner_bytes,
            expected_sha256=owner_digest,
            expected_identity=(
                int(owner_identity.get("device", -1)),
                int(owner_identity.get("inode", -1)),
            ),
        ):
            raise ProviderError("Provider transaction released lock owner changed; preserved")
        lock_identity_row = marker.get("lock_root_identity")
        if (
            not isinstance(lock_identity_row, list)
            or len(lock_identity_row) != 2
            or not all(isinstance(value, int) for value in lock_identity_row)
        ):
            raise ProviderError("Provider transaction lock has no durable directory identity; preserved")
        released_identity = (int(lock_identity_row[0]), int(lock_identity_row[1]))
        if not _provider_cache.delete_plain_directory_if_exact(
            released,
            expected_identity=released_identity,
            quarantine_token=hashlib.sha256(b"released-install-lock").hexdigest(),
        ):
            raise ProviderError("Provider transaction released lock directory changed; preserved")
    cleanup_root, intent_path, completed_path = _prepare_transaction_cleanup_claim(
        transaction_root,
        marker,
    )
    _finalize_claimed_transaction_cleanup(
        cleanup_root,
        marker,
        intent_path=intent_path,
        completed_path=completed_path,
    )
    _cleanup_owned_journal_temps(cleanup_root.parent, marker)


def _cleanup_owned_journal_temps(managed_root: Path, marker: dict[str, Any]) -> None:
    """Preserve cross-process journal temporaries whose ownership is not durable.

    A self-describing JSON file is not deletion authority.  The temporary is
    outside the transaction tree so it cannot block recovery; a future
    process leaves it untouched even when its contents mimic a real journal.
    """

    del managed_root, marker


def _committed_provider_rows_are_exact(
    target_root: Path,
    *,
    transaction_id: str,
    runtime: dict[str, Any],
    receipt: dict[str, Any],
    specs: list[ProviderSpec],
) -> bool:
    """Validate committed Provider rows against locked specs and live files.

    Equality between the runtime manifest and final receipt is necessary but
    not sufficient: both files are transaction outputs and could have been
    partially replaced together.  The locked Provider specs, canonical
    managed layout, per-Provider receipt, live file hashes, and Provider Hub
    resolver are independent constraints used here as the commit proof.
    """

    managed_root = target_root / MANAGED_DIRECTORY
    runtime_rows = runtime.get("providers")
    receipt_rows = receipt.get("providers")
    expected_ids = [spec.provider_id for spec in specs]
    if (
        not isinstance(runtime_rows, list)
        or not isinstance(receipt_rows, list)
        or len(runtime_rows) != len(specs)
        or len(receipt_rows) != len(specs)
        or runtime_rows != receipt_rows
        or [str(row.get("id") or "") for row in runtime_rows if isinstance(row, dict)] != expected_ids
        or len(set(expected_ids)) != len(expected_ids)
    ):
        return False
    resolver = _load_provider_resolver()
    for spec, row in zip(specs, runtime_rows):
        if not isinstance(row, dict):
            return False
        expected_source_revision = str(
            spec.lock.get("git_commit")
            or spec.lock.get("artifact_sha256_or_registry_integrity")
            or ""
        )
        runtime_root = Path(str(row.get("runtime_root") or ""))
        expected_runtime_root = _provider_target(managed_root, spec)
        provider_receipt_path = Path(str(row.get("install_receipt") or ""))
        if (
            row.get("id") != spec.provider_id
            or row.get("active_version") != spec.version
            or str(row.get("provider_source_revision") or "") != expected_source_revision
            or row.get("adapter_version") != spec.adapter_version
            or row.get("health_status") != "healthy"
            or runtime_root != expected_runtime_root
            or _is_indirect(runtime_root)
            or not runtime_root.is_dir()
            or provider_receipt_path != runtime_root / ".wuyong-provider-receipt.json"
            or _is_indirect(provider_receipt_path)
            or not provider_receipt_path.is_file()
        ):
            return False
        provider_receipt = _load_json(provider_receipt_path, f"committed {spec.provider_id} receipt")
        detail = provider_receipt.get("detail")
        if (
            provider_receipt.get("schema_version") != "wuyong-provider-stage-receipt/v1"
            or provider_receipt.get("installation_id") != transaction_id
            or provider_receipt.get("provider_id") != spec.provider_id
            or provider_receipt.get("provider_version") != spec.version
            or str(provider_receipt.get("provider_source_revision") or "") != expected_source_revision
            or provider_receipt.get("adapter_version") != spec.adapter_version
            or provider_receipt.get("status") != "healthy"
            or provider_receipt.get("payload_root") != str(runtime_root)
            or not isinstance(detail, dict)
            or detail.get("payload_identity") != _provider_payload_identity(runtime_root)
        ):
            return False

        # Every executable/library identity in the runtime row must agree with
        # the per-Provider receipt and the live regular file.  Provider CLI
        # entries and libraries are always inside the managed payload; a host
        # interpreter (Node) may be external but is still hash-bound.
        for path_field, hash_field, must_be_managed in (
            ("executable", "executable_sha256", True),
            ("interpreter", "interpreter_sha256", False),
            ("library_entry", "library_entry_sha256", True),
            ("library_interpreter", "library_interpreter_sha256", True),
        ):
            raw_path = str(row.get(path_field) or "")
            raw_digest = str(row.get(hash_field) or "")
            if raw_path != str(provider_receipt.get(path_field) or "") or raw_digest != str(provider_receipt.get(hash_field) or ""):
                return False
            if not raw_path:
                if raw_digest:
                    return False
                continue
            identity_path = Path(raw_path)
            if must_be_managed:
                try:
                    identity_path.relative_to(runtime_root)
                except ValueError:
                    return False
            if _is_indirect(identity_path) or not identity_path.is_file() or _file_sha256(identity_path) != raw_digest:
                return False

        for identity_name in (
            "platform_package_manifest",
            "platform_launcher",
            "platform_cli_entry",
            "platform_kernel",
        ):
            raw_path = str(row.get(identity_name) or "")
            raw_digest = str(row.get(f"{identity_name}_sha256") or "")
            if raw_path != str(provider_receipt.get(identity_name) or "") or raw_digest != str(provider_receipt.get(f"{identity_name}_sha256") or ""):
                return False
            if not raw_path:
                if raw_digest:
                    return False
                continue
            identity_path = Path(raw_path)
            try:
                identity_path.relative_to(runtime_root)
            except ValueError:
                return False
            if _is_indirect(identity_path) or not identity_path.is_file() or _file_sha256(identity_path) != raw_digest:
                return False
        if spec.provider_id == "codegraph" and any(
            row.get(key) != provider_receipt.get(key)
            for key in ("platform_package", "platform_package_integrity")
        ):
            return False
        resolver.resolve_provider(
            target_root,
            spec.provider_id,
            expected_version=spec.version,
            expected_adapter_version=spec.adapter_version,
        )
    return True


def _legacy_report_is_exact(owner: dict[str, Any], report: Any) -> bool:
    """Revalidate every selected legacy observation from immutable intent."""

    if not isinstance(report, dict):
        return False
    selected_ids = owner.get("legacy_selected_provider_ids")
    selection_is_default = owner.get("legacy_selection_is_default")
    if not isinstance(selected_ids, list) or not isinstance(selection_is_default, bool):
        return False
    selected = [str(value or "") for value in selected_ids]
    if "" in selected or len(selected) != len(set(selected)):
        return False
    if not selected:
        return (
            selection_is_default is False
            and report.get("status") == "skipped"
            and int(report.get("exit_code", 1)) == 0
            and report.get("providers") == []
        )
    manifest = _legacy_adapters.load_manifest()
    static_rows = {
        str(row.get("id") or ""): row
        for row in manifest.get("providers") or []
        if isinstance(row, dict)
    }
    if not set(selected).issubset(static_rows):
        return False
    if selection_is_default and selected != list(_legacy_adapters.DEFAULT_PROVIDER_IDS):
        return False
    observations = report.get("providers")
    if (
        report.get("mode") != "ensure"
        or report.get("upgrade_policy") != "never"
        or report.get("status") not in {"ready", "ready-with-optional-unavailable"}
        or int(report.get("exit_code", 1)) != 0
        or not isinstance(observations, list)
        or len(observations) != len(selected)
        or [str(row.get("provider_id") or "") for row in observations if isinstance(row, dict)] != selected
    ):
        return False
    context = _legacy_adapters.BootstrapContext(
        codex_home=Path(str(owner.get("legacy_codex_home") or "")),
        home=Path(str(owner.get("legacy_home") or "")),
        platform=str(owner.get("legacy_platform") or ""),
        scope="codex-home",
    )
    adapter = _legacy_adapters.LegacyProviderAdapter(manifest, context)
    identity_fields = (
        "installed_version",
        "version_status",
        "install_kind",
        "provider_receipt_path",
        "provider_receipt_sha256",
        "provider_observation_receipt_path",
        "provider_observation_receipt_sha256",
    )
    for provider_id, observation in zip(selected, observations):
        if not isinstance(observation, dict):
            return False
        required = bool(static_rows[provider_id].get("required"))
        status = str(observation.get("status") or "")
        if observation.get("required") is not required:
            return False
        if required and status not in {"present", "installed"}:
            return False
        if not required and status not in {"present", "installed", "optional-present", "optional-unavailable"}:
            return False
        detected = adapter.detect(provider_id, offline=True)
        if status == "optional-unavailable":
            if required or detected.get("status") not in {"missing", "provider-query-failed"}:
                return False
            continue
        if detected.get("status") != "present" or detected.get("identity_status") != "verified":
            return False
        if any(
            str(observation.get(field) or "") != str(detected.get(field) or "")
            for field in identity_fields
        ):
            return False
    return True


def _published_installation_is_complete(
    target_root: Path,
    *,
    transaction_id: str,
    catalog: dict[str, Any],
    lock: dict[str, Any],
    compatibility: dict[str, Any],
    specs: list[ProviderSpec],
    skills: list[dict[str, str]],
    legacy_owner: dict[str, Any],
) -> bool:
    """Prove that the final success receipt and every visible payload agree."""

    managed_root = target_root / MANAGED_DIRECTORY
    runtime_path = managed_root / RUNTIME_MANIFEST
    receipt_path = managed_root / INSTALL_RECEIPT
    try:
        if any(not path.is_file() or _is_indirect(path) for path in (runtime_path, receipt_path)):
            return False
        runtime = _load_json(runtime_path, "committed Provider runtime")
        receipt = _load_json(receipt_path, "committed Provider install receipt")
        if (
            receipt.get("schema_version") != "wuyong-provider-install-receipt/v1"
            or receipt.get("status") != "success"
            or receipt.get("installation_id") != transaction_id
            or runtime.get("installation_id") != transaction_id
            or runtime.get("catalog_digest") != _canonical_digest(catalog)
            or runtime.get("lock_digest") != _canonical_digest(lock)
            or runtime.get("compatibility_digest") != _canonical_digest(compatibility)
        ):
            return False
        transaction_root = managed_root / f".transaction-{transaction_id[:12]}"
        transaction_marker = _load_json(
            transaction_root / TRANSACTION_MARKER,
            "committed Provider transaction journal",
        )
        if (
            transaction_marker.get("transaction_id") != transaction_id
            or receipt.get("transaction_payload_identity")
            != transaction_marker.get("transaction_payload_identity")
        ):
            return False
        runtime_identity = transaction_marker.get("runtime_target_identity")
        receipt_identity = transaction_marker.get("receipt_target_identity")
        if (
            not isinstance(runtime_identity, dict)
            or not isinstance(receipt_identity, dict)
            or _provider_cache.regular_file_cleanup_identity(runtime_path) != runtime_identity
            or _provider_cache.regular_file_cleanup_identity(receipt_path) != receipt_identity
        ):
            return False
        expected_provider_ids = [spec.provider_id for spec in specs]
        expected_cleanup = _expected_transaction_cleanup_receipt(managed_root, transaction_id)
        if (
            receipt.get("provider_group") != PROVIDER_GROUP
            or receipt.get("provider_install_order") != expected_provider_ids
            or receipt.get("skill_install_started_after_provider_commit") is not True
            or receipt.get("global_side_effects") != []
            or receipt.get("transaction_cleanup") != expected_cleanup
        ):
            return False
        if not _committed_provider_rows_are_exact(
            target_root,
            transaction_id=transaction_id,
            runtime=runtime,
            receipt=receipt,
            specs=specs,
        ):
            return False
        installed_rows = receipt.get("skills")
        if not isinstance(installed_rows, list) or len(installed_rows) != len(skills):
            return False
        installed_names = [str(row.get("name") or "") for row in installed_rows if isinstance(row, dict)]
        requested_names = [row["name"] for row in skills]
        if len(installed_names) != len(installed_rows) or installed_names != requested_names or len(set(installed_names)) != len(installed_names):
            return False
        for expected, observed in zip(skills, installed_rows):
            if (
                not isinstance(observed, dict)
                or any(observed.get(key) != value for key, value in expected.items())
                or observed.get("install_kind") not in {
                    "copy-transaction",
                    "copy-fallback-transaction",
                    "symlink-transaction",
                }
            ):
                return False
        cross = receipt.get("cross_verification")
        expected_cross = "pass" if skills else "not-requested"
        if not isinstance(cross, dict) or cross.get("status") != expected_cross:
            return False
        if skills:
            expected_commands = ["list", "doctor", *[f"resolve {provider_id}" for provider_id in expected_provider_ids]]
            command_rows = cross.get("provider_cli_checks")
            if (
                cross.get("provider_ids") != expected_provider_ids
                or cross.get("public_skill_count") != len(skills)
                or cross.get("provider_brands_public") is not False
                or cross.get("old_archify_path_compatible") is not True
                or not isinstance(command_rows, list)
                or [row.get("command") for row in command_rows if isinstance(row, dict)] != expected_commands
                or len(command_rows) != len(expected_commands)
                or any(
                    not isinstance(row, dict)
                    or row.get("exit_code") != 0
                    or row.get("timed_out") is not False
                    or row.get("truncated") is not False
                    or row.get("background_processes_started") is not False
                    for row in command_rows
                )
            ):
                return False
            runtime_by_id = {str(row["id"]): row for row in runtime["providers"]}
            for command_row in command_rows:
                command = str(command_row["command"])
                validated = command_row.get("validated_result")
                if not isinstance(validated, dict) or validated.get("status") != "pass":
                    return False
                if command == "list":
                    if (
                        validated.get("installation_id") != transaction_id
                        or validated.get("provider_ids") != expected_provider_ids
                    ):
                        return False
                elif command == "doctor":
                    if validated.get("provider_ids") != expected_provider_ids:
                        return False
                elif command.startswith("resolve "):
                    provider_id = command.removeprefix("resolve ")
                    runtime_row = runtime_by_id.get(provider_id)
                    if (
                        runtime_row is None
                        or validated.get("provider_id") != provider_id
                        or validated.get("runtime_root") != runtime_row.get("runtime_root")
                        or validated.get("executable") != runtime_row.get("executable")
                        or validated.get("install_receipt") != runtime_row.get("install_receipt")
                    ):
                        return False
                else:
                    return False
        elif set(cross) != {"status"}:
            return False
        if not _legacy_report_is_exact(legacy_owner, receipt.get("legacy_providers")):
            return False
        legacy_observations = receipt["legacy_providers"].get("providers") or []
        expected_installed_legacy = {
            str(row.get("provider_id") or "")
            for row in legacy_observations
            if isinstance(row, dict) and row.get("status") == "installed"
        }
        journal_legacy_claims = transaction_marker.get("legacy_claims")
        if not isinstance(journal_legacy_claims, list):
            return False
        journal_legacy_ids = [
            str(row.get("provider_id") or "")
            for row in journal_legacy_claims
            if isinstance(row, dict)
        ]
        if (
            len(journal_legacy_ids) != len(journal_legacy_claims)
            or len(set(journal_legacy_ids)) != len(journal_legacy_ids)
            or set(journal_legacy_ids) != expected_installed_legacy
        ):
            return False
        for skill in skills:
            source = (ROOT / skill["path"]).resolve(strict=True)
            target = target_root / skill["name"]
            if target.is_symlink():
                if target.resolve(strict=True) != source:
                    return False
            elif not target.is_dir() or _is_indirect(target) or _skill_payload_identity(target) != _skill_payload_identity(source):
                return False
        return True
    except (OSError, ProviderError, ValueError):
        return False


def _published_legacy_installation_is_complete(
    target_root: Path,
    *,
    transaction_id: str,
    lock_nonce: str,
    owner: dict[str, Any],
    claims: list[Any],
) -> bool:
    receipt_path = target_root / MANAGED_DIRECTORY / LEGACY_INSTALL_RECEIPT
    try:
        if not receipt_path.is_file() or _is_indirect(receipt_path):
            return False
        receipt = _load_json(receipt_path, "legacy Provider commit receipt")
        if (
            receipt.get("schema_version") != "wuyong-legacy-provider-install-receipt/v1"
            or receipt.get("status") != "success"
            or receipt.get("installation_id") != transaction_id
            or receipt.get("lock_nonce") != lock_nonce
            or Path(os.path.abspath(str(receipt.get("target_root") or ""))) != Path(os.path.abspath(target_root))
        ):
            return False
        transaction_marker = _load_json(
            target_root / MANAGED_DIRECTORY / f".transaction-{transaction_id[:12]}" / TRANSACTION_MARKER,
            "legacy Provider committed transaction journal",
        )
        if (
            transaction_marker.get("transaction_id") != transaction_id
            or receipt.get("transaction_payload_identity")
            != transaction_marker.get("transaction_payload_identity")
        ):
            return False
        receipt_identity = transaction_marker.get("legacy_receipt_target_identity")
        if (
            not isinstance(receipt_identity, dict)
            or _provider_cache.regular_file_cleanup_identity(receipt_path) != receipt_identity
        ):
            return False
        legacy_report = receipt.get("legacy_report")
        raw_observations = receipt.get("providers")
        raw_claim_receipts = receipt.get("claims")
        raw_journal_claims = claims
        if (
            not _legacy_report_is_exact(owner, legacy_report)
            or not isinstance(raw_observations, list)
            or legacy_report.get("providers") != raw_observations
            or not isinstance(raw_claim_receipts, list)
            or not isinstance(raw_journal_claims, list)
        ):
            return False
        observation_rows = {
            str(row.get("provider_id") or ""): row
            for row in raw_observations
            if isinstance(row, dict)
        }
        receipt_claim_rows = {
            str(row.get("provider_id") or ""): row
            for row in raw_claim_receipts
            if isinstance(row, dict)
        }
        journal_claim_rows = {
            str(row.get("provider_id") or ""): row
            for row in raw_journal_claims
            if isinstance(row, dict)
        }
        if (
            "" in observation_rows
            or "" in receipt_claim_rows
            or "" in journal_claim_rows
            or len(observation_rows) != len(raw_observations)
            or len(receipt_claim_rows) != len(raw_claim_receipts)
            or len(journal_claim_rows) != len(raw_journal_claims)
            or set(receipt_claim_rows) != set(journal_claim_rows)
            or not set(receipt_claim_rows).issubset(observation_rows)
        ):
            return False
        expected_claim_ids = {
            provider_id
            for provider_id, observation in observation_rows.items()
            if observation.get("status") == "installed"
        }
        if set(receipt_claim_rows) != expected_claim_ids:
            return False

        for provider_id, row in receipt_claim_rows.items():
            target = Path(str(row.get("target") or ""))
            claim_row = journal_claim_rows[provider_id]
            expected_target, expected_parent = _validated_legacy_target(owner, provider_id)
            if (
                target != expected_target
                or target != Path(str(claim_row.get("target") or ""))
                or target.parent != expected_parent
                or not target.is_dir()
                or _is_indirect(target)
                or row.get("payload_identity")
                != _filtered_tree_identity(target, {_legacy_adapters.INSTALL_TRANSACTION_MARKER})
                or claim_row.get("payload_identity") != row.get("payload_identity")
            ):
                return False
        return True
    except (OSError, ProviderError, ValueError):
        return False


def _validated_legacy_target(owner: dict[str, Any], provider_id: str) -> tuple[Path, Path]:
    """Validate one immutable legacy target without resolving away lexical links."""

    raw_codex_home = str(owner.get("legacy_codex_home") or "")
    raw_home = str(owner.get("legacy_home") or "")
    platform_name = str(owner.get("legacy_platform") or "")
    if not raw_codex_home or not raw_home or platform_name not in {"windows", "linux", "macos"}:
        raise ProviderError("legacy Provider owner roots are incomplete")
    codex_home = Path(raw_codex_home).expanduser().absolute()
    home = Path(raw_home).expanduser().absolute()
    for root, label in ((codex_home, "legacy CODEX_HOME"), (home, "legacy HOME")):
        _assert_plain_existing_ancestry(root, label)
        if _lexists(root) and (_is_indirect(root) or not root.is_dir()):
            raise ProviderError(f"{label} is indirect or has the wrong type: {root}")
    if provider_id != "cli-anything":
        raise ProviderError(f"unknown legacy Provider in transaction: {provider_id}")
    target, parent = codex_home / "skills" / "cli-anything", codex_home / "skills"
    recorded_targets = owner.get("legacy_targets")
    if not isinstance(recorded_targets, dict) or str(target) != str(recorded_targets.get(provider_id) or ""):
        raise ProviderError("legacy Provider target differs from its immutable owner")
    _assert_plain_existing_ancestry(parent, f"legacy {provider_id} parent")
    if _lexists(parent) and (_is_indirect(parent) or not parent.is_dir()):
        raise ProviderError(f"legacy {provider_id} parent is indirect or has the wrong type")
    return target, parent


def _released_lock_owner(
    released_lock: Path,
    *,
    transaction_id: str,
    lock_nonce: str,
    transaction_root: Path,
) -> dict[str, Any]:
    """Load a released lock only after its complete immutable shape is proven."""

    if (
        not _lexists(released_lock)
        or _is_indirect(released_lock)
        or not released_lock.is_dir()
        or {child.name for child in released_lock.iterdir()} != {TRANSACTION_OWNER}
    ):
        raise ProviderError("released Provider transaction lock is missing, indirect or malformed")
    owner_path = released_lock / TRANSACTION_OWNER
    if _is_indirect(owner_path) or not owner_path.is_file():
        raise ProviderError("released Provider transaction owner is missing or indirect")
    payload = _load_json(owner_path, "released Provider transaction owner")
    marker_path = transaction_root / TRANSACTION_MARKER
    if _is_indirect(marker_path) or not marker_path.is_file():
        raise ProviderError("released Provider transaction journal is missing or indirect")
    marker = _load_json(marker_path, "released Provider transaction journal")
    identity_fields = (
        "transaction_id",
        "target_root",
        "transaction_root",
        "transaction_root_identity",
        "lock_root_identity",
        "lock_nonce",
        "owner_pid",
        "owner_process_start_identity",
        "journal_slot_identities",
        "legacy_selected_provider_ids",
        "legacy_selection_is_default",
    )
    if (
        payload.get("schema_version") != "wuyong-provider-install-owner/v1"
        or payload != marker.get("immutable_owner")
        or any(payload.get(field) != marker.get(field) for field in identity_fields)
        or payload.get("transaction_id") != transaction_id
        or payload.get("lock_nonce") != lock_nonce
        or Path(os.path.abspath(str(payload.get("transaction_root") or "")))
        != Path(os.path.abspath(transaction_root))
    ):
        raise ProviderError("released Provider transaction owner identity changed")
    return payload


def _release_install_lock_exact(lock_root: Path, released: Path, marker: dict[str, Any]) -> None:
    """Move only the directory object recorded when this transaction began."""

    raw_identity = marker.get("lock_root_identity")
    if (
        not isinstance(raw_identity, list)
        or len(raw_identity) != 2
        or not all(isinstance(value, int) for value in raw_identity)
    ):
        raise ProviderError("Provider transaction lock has no durable directory identity")
    if _lexists(released):
        raise ProviderError("released Provider transaction lock target already exists")
    try:
        _provider_cache.claim_path_no_replace(
            lock_root,
            released,
            expected_source_identity=(int(raw_identity[0]), int(raw_identity[1])),
        )
    except (OSError, _provider_cache.CacheError) as exc:
        raise ProviderError(f"Provider transaction lock release failed safely: {exc}") from exc


def _assert_supported_legacy_selection(journal: dict[str, Any]) -> None:
    """Preserve older transactions whose Provider set we can no longer verify."""

    selected = journal.get("legacy_selected_provider_ids", [])
    if not isinstance(selected, list) or any(not isinstance(item, str) for item in selected):
        raise ProviderError("legacy Provider selection is malformed; transaction preserved")
    unsupported = sorted(set(selected) - set(_legacy_adapters.TRUSTED_PROVIDER_IDS))
    if unsupported:
        raise ProviderError(
            "unsupported legacy Provider selection; transaction preserved: "
            + ", ".join(unsupported)
        )


def _resume_claimed_transaction_cleanups(managed_root: Path) -> list[str]:
    """Finish cleanup roots that still contain a durable transaction journal."""

    cleaned: list[str] = []
    for cleanup_root in managed_root.glob(f"{TRANSACTION_CLEANUP_ROOT_PREFIX}*"):
        if _is_indirect(cleanup_root) or not cleanup_root.is_dir():
            continue
        suffix = cleanup_root.name.removeprefix(TRANSACTION_CLEANUP_ROOT_PREFIX)
        if not re.fullmatch(r"[0-9a-f]{12}", suffix):
            continue
        primary = cleanup_root / TRANSACTION_MARKER
        secondary = cleanup_root / TRANSACTION_JOURNAL_SECONDARY
        if not _lexists(primary) and not _lexists(secondary):
            # No durable journal remains.  This non-canonical empty residue is
            # deliberately preserved rather than being granted ownership by
            # its name alone.
            continue
        try:
            marker = _load_transaction_journal(primary, "claimed Provider transaction cleanup")
        except ProviderError:
            continue
        _assert_supported_legacy_selection(marker)
        transaction_id = str(marker.get("transaction_id") or "")
        if not re.fullmatch(r"[0-9a-f]{32}", transaction_id) or transaction_id[:12] != suffix:
            raise ProviderError("claimed Provider transaction cleanup identity is malformed")
        expected_root, intent_path, completed_path = _transaction_cleanup_paths(
            managed_root,
            transaction_id,
        )
        original_root = managed_root / f".transaction-{transaction_id[:12]}"
        root_identity_row = marker.get("transaction_root_identity")
        if (
            cleanup_root != expected_root
            or Path(os.path.abspath(str(marker.get("transaction_root") or "")))
            != Path(os.path.abspath(original_root))
            or marker.get("state") != "cleanup-started"
            or not isinstance(root_identity_row, list)
            or len(root_identity_row) != 2
            or _path_identity(cleanup_root) != (int(root_identity_row[0]), int(root_identity_row[1]))
            or not _lexists(intent_path)
            or _is_indirect(intent_path)
            or not intent_path.is_file()
        ):
            raise ProviderError("claimed Provider transaction cleanup cannot be proven; preserved")
        intent = _load_json_file(intent_path, "Provider transaction cleanup intent")
        if (
            intent.get("schema_version") != "wuyong-provider-transaction-cleanup-intent/v1"
            or intent.get("transaction_id") != transaction_id
            or intent.get("target_root") != marker.get("target_root")
            or Path(os.path.abspath(str(intent.get("transaction_root") or "")))
            != Path(os.path.abspath(original_root))
            or Path(os.path.abspath(str(intent.get("cleanup_root") or "")))
            != Path(os.path.abspath(cleanup_root))
            or intent.get("cleanup_root_identity") != root_identity_row
            or intent.get("status") != "pending"
        ):
            raise ProviderError("claimed Provider transaction cleanup intent changed; preserved")
        _finalize_claimed_transaction_cleanup(
            cleanup_root,
            marker,
            intent_path=intent_path,
            completed_path=completed_path,
        )
        cleaned.append(transaction_id)
    return cleaned


def _migrate_pre_verification_output_diagnostic(
    transaction_root: Path,
    marker: dict[str, Any],
    specs: list[ProviderSpec],
) -> dict[str, Any] | None:
    """Recognize one bounded pre-intent Graphify failure without deleting it."""

    if (
        marker.get("state") != "cleanup-started"
        or marker.get("provider_verification_intent") is not None
        or marker.get("operation_kind") is not None
    ):
        return None
    failure_identity = marker.get("failure_receipt_identity")
    failure_path = transaction_root / "failure-receipt.json"
    if (
        not isinstance(failure_identity, dict)
        or _is_indirect(failure_path)
        or not failure_path.is_file()
        or _provider_cache.regular_file_cleanup_identity(failure_path)
        != failure_identity
    ):
        return None
    failure = _load_json(failure_path, "pre-intent Provider verification failure")
    transaction_id = str(marker.get("transaction_id") or "")
    if (
        failure.get("schema_version") != "wuyong-provider-install-failure/v1"
        or failure.get("installation_id") != transaction_id
        or failure.get("target_root") != marker.get("target_root")
        or failure.get("status") != "rolled-back"
        or failure.get("rollback_problems") != []
        or failure.get("error")
        != "graphify: Provider verification produced an unregistered staging output"
    ):
        return None
    claims = marker.get("provider_claims")
    expected_ids = {spec.provider_id for spec in specs}
    if not isinstance(claims, list) or any(not isinstance(row, dict) for row in claims):
        return None
    claim_map = {str(row.get("provider_id") or ""): row for row in claims}
    if len(claim_map) != len(claims) or set(claim_map) != expected_ids:
        return None
    graphify_claim = claim_map.get("graphify")
    if not isinstance(graphify_claim, dict):
        return None
    stage_directory = str(graphify_claim.get("stage_directory") or "")
    stage_root = transaction_root / "s"
    work_root = stage_root / stage_directory
    baseline = graphify_claim.get("stage_cleanup_identity")
    raw_stage_identity = marker.get("provider_stage_root_identity")
    if (
        stage_directory != "g"
        or not isinstance(baseline, dict)
        or not isinstance(raw_stage_identity, list)
        or len(raw_stage_identity) != 2
        or _is_indirect(stage_root)
        or not stage_root.is_dir()
        or _path_identity(stage_root)
        != (int(raw_stage_identity[0]), int(raw_stage_identity[1]))
        or {child.name for child in stage_root.iterdir()} != {stage_directory}
        or _is_indirect(work_root)
        or not work_root.is_dir()
    ):
        return None
    observed = _tree_cleanup_identity(work_root)
    if observed.get("root_identity") != baseline.get("root_identity"):
        return None
    baseline_rows = {
        str(row.get("path") or ""): row
        for row in baseline.get("entries") or []
        if isinstance(row, dict)
    }
    observed_rows = {
        str(row.get("path") or ""): row
        for row in observed.get("entries") or []
        if isinstance(row, dict)
    }
    if (
        len(baseline_rows) != int(baseline.get("entry_count", -1))
        or len(observed_rows) != int(observed.get("entry_count", -1))
    ):
        return None
    for relative, row in observed_rows.items():
        if relative == "provisional-receipt.json" or relative == "verification-state" or relative.startswith("verification-state/"):
            continue
        if baseline_rows.get(relative) != row:
            return None
    verification_root = work_root / "verification-state"
    if _is_indirect(verification_root) or not verification_root.is_dir():
        return None
    verification_identity = _tree_cleanup_identity(verification_root)
    verification_entries = verification_identity.get("entries")
    if not isinstance(verification_entries, list):
        return None
    verification_files = [row for row in verification_entries if row.get("kind") == "file"]
    verification_directories = [row for row in verification_entries if row.get("kind") == "directory"]
    if (
        len(verification_entries) > MAX_VERIFICATION_ENTRIES
        or len(verification_files) > MAX_VERIFICATION_FILES
        or len(verification_directories) > MAX_VERIFICATION_DIRECTORIES
        or int(verification_identity.get("total_bytes", -1)) > MAX_OUTPUT_BYTES
        or any(
            len(Path(str(row.get("path") or "")).parts) > MAX_VERIFICATION_DEPTH
            or len(str(row.get("path") or "")) > MAX_VERIFICATION_RELATIVE_PATH
            or (
                os.name == "nt"
                and len(str(verification_root / str(row.get("path") or "")))
                > WINDOWS_PROVIDER_PATH_BUDGET
            )
            for row in verification_entries
        )
    ):
        return None
    provisional_path = work_root / "provisional-receipt.json"
    if _is_indirect(provisional_path) or not provisional_path.is_file():
        return None
    provisional = _load_json(provisional_path, "pre-intent Graphify verification receipt")
    graphify_spec = next((spec for spec in specs if spec.provider_id == "graphify"), None)
    expected_actions = ["version", "smoke", "fixture-code-only-extraction"]
    verification_rows = provisional.get("verification")
    if (
        graphify_spec is None
        or provisional.get("schema_version") != "wuyong-provider-stage-receipt/v1"
        or provisional.get("provider_id") != "graphify"
        or provisional.get("provider_version") != graphify_spec.version
        or provisional.get("adapter_version") != graphify_spec.adapter_version
        or provisional.get("payload_root") != str(work_root / "payload")
        or provisional.get("status") != "verified"
        or provisional.get("background_processes_started") is not False
        or not isinstance(verification_rows, list)
        or [row.get("action") for row in verification_rows if isinstance(row, dict)]
        != expected_actions
        or len(verification_rows) != len(expected_actions)
        or any(
            not isinstance(row, dict)
            or row.get("exit_code") != 0
            or row.get("timed_out") is not False
            or row.get("truncated") is not False
            or row.get("background_processes_started") is not False
            for row in verification_rows
        )
        or (provisional.get("capability_fixture") or {}).get("capabilities")
        != ["code-only-extraction"]
    ):
        return None
    diagnostic = {
        "provider_id": "graphify",
        "verification_entry_count": len(verification_entries),
        "verification_total_bytes": int(verification_identity.get("total_bytes", -1)),
        "observed_stage_manifest_digest": str(observed.get("manifest_digest") or ""),
        "migration": "pre-verification-output-intent/v1",
    }
    intent = {
        "provider_id": "graphify",
        "stage_directory": stage_directory,
        "stage_root_identity": list(raw_stage_identity),
        "work_root": str(work_root),
        "phase": "abandoned-interrupted-output",
        "compatibility_mode": "pre-verification-output-intent/v1",
        "deletion_authority": False,
        "remaining_stage_cleanup_identity": observed,
        "verification_output_identity": verification_identity,
        "diagnostic": diagnostic,
    }
    migrated = dict(marker)
    migrated.update(
        {
            "state": "abandoned-provider-verification",
            "provider_verification_intent": intent,
            "abandoned_reason": "pre-intent Provider verification output preserved for manual cleanup",
            "updated_at": _utc_now(),
        }
    )
    _write_json_atomic_replace(transaction_root / TRANSACTION_MARKER, migrated)
    return _load_json(
        transaction_root / TRANSACTION_MARKER,
        "migrated Provider verification diagnostic",
    )


def _released_unclaimed_provider_stage_is_diagnostic(
    transaction_root: Path,
    managed_root: Path,
    marker: dict[str, Any],
    specs: list[ProviderSpec],
) -> bool:
    """Preserve failed private staging without learning its output ownership.

    An unclaimed stage, or a first-install verification whose process has
    closed before any visible commit, can remain after exact cleanup stops.
    The immutable failure pair and released lock prove an ended attempt.
    No output is accepted as a Provider or granted cleanup authority here.
    """
    if (
        marker.get("state") not in {"rollback-cleanup-ready", "cleanup-started"}
        or marker.get("operation_kind") is not None
        or marker.get("legacy_claims") != []
        or marker.get("skill_claims", []) != []
        or marker.get("backup_claims", []) != []
    ):
        return False
    claims = marker.get("provider_claims")
    intent = marker.get("provider_verification_intent")
    staged_claims: dict[str, dict[str, Any]] = {}
    if claims != [] or intent is not None:
        # Staged claims are not visible commit claims.  Preserve only the
        # first-install boundary with an independently ended verifier.
        if (
            marker.get("initial_installation_present") is not False
            or not isinstance(claims, list) or len(claims) != len(specs)
            or any(not isinstance(row, dict) for row in claims)
            or not isinstance(intent, dict)
            or intent.get("phase") != "process-closed"
            or intent.get("process_tree_closed") is not True
            or any(marker.get(name) is not None for name in (
                "runtime_target_identity", "receipt_target_identity",
                "metadata_target_cleanup_identity", "backup_root_identity",
            ))
        ):
            return False
        by_id = {str(row.get("provider_id") or ""): row for row in claims}
        if len(by_id) != len(claims) or set(by_id) != {spec.provider_id for spec in specs}:
            return False
        for spec in specs:
            row = by_id[spec.provider_id]
            if (
                row.get("stage_directory") != spec.stage_directory
                or row.get("target") != str(_provider_target(managed_root, spec))
                or not isinstance(row.get("stage_cleanup_identity"), dict)
            ):
                return False
            staged_claims[spec.stage_directory] = row
        if (
            intent.get("provider_id") not in by_id
            or intent.get("stage_directory") != by_id[intent["provider_id"]].get("stage_directory")
        ):
            return False
        process = intent.get("active_process")
        if (
            not isinstance(process, dict)
            or process.get("tree_closed") is not True
            or not isinstance(process.get("pid"), int) or process["pid"] <= 0
            or not isinstance(process.get("process_start_identity"), str)
            or not process["process_start_identity"]
        ):
            return False
        process_status, observed_identity = _inspect_process_start_identity(process["pid"])
        if process_status == "unavailable" or (
            process_status == "present" and observed_identity == process["process_start_identity"]
        ):
            return False
    stage_root = transaction_root / "s"
    raw_identity = marker.get("provider_stage_root_identity")
    if (
        not isinstance(raw_identity, list) or len(raw_identity) != 2
        or _is_indirect(stage_root) or not stage_root.is_dir()
        or _path_identity(stage_root) != tuple(raw_identity)
    ):
        return False
    children = list(stage_root.iterdir())
    if not children or any(
        child.name not in {spec.stage_directory for spec in specs}
        or _is_indirect(child) or not child.is_dir()
        for child in children
    ):
        return False
    for child in children:
        if staged_claims:
            identity = staged_claims[child.name]["stage_cleanup_identity"].get("root_identity")
            if not isinstance(identity, list) or len(identity) != 2 or _path_identity(child) != tuple(identity):
                return False
    transaction_id = str(marker.get("transaction_id") or "")
    local = transaction_root / "failure-receipt.json"
    durable = managed_root / f"provider-install-failure-{transaction_id}.json"
    expected = marker.get("failure_receipt_identity")
    if (
        not isinstance(expected, dict)
        or _is_indirect(local) or not local.is_file()
        or _provider_cache.regular_file_cleanup_identity(local) != expected
        or _is_indirect(durable) or not durable.is_file()
        or local.stat().st_size > MAX_FAILURE_RECEIPT_BYTES
        or durable.stat().st_size != local.stat().st_size
        or local.read_bytes() != durable.read_bytes()
    ):
        return False
    failure = _load_json(local, "released unclaimed Provider stage failure")
    if (
        failure.get("schema_version") != "wuyong-provider-install-failure/v1"
        or failure.get("installation_id") != transaction_id
        or failure.get("target_root") != str(managed_root.parent.resolve(strict=True))
        or failure.get("status") != "rolled-back"
        or failure.get("rollback_problems") != []
    ):
        return False
    released = transaction_root / "released-install-lock"
    _released_lock_owner(
        released,
        transaction_id=transaction_id,
        lock_nonce=str(marker.get("lock_nonce") or ""),
        transaction_root=transaction_root,
    )
    raw_lock_identity = marker.get("lock_root_identity")
    if (
        not isinstance(raw_lock_identity, list)
        or len(raw_lock_identity) != 2
        or _path_identity(released) != (int(raw_lock_identity[0]), int(raw_lock_identity[1]))
    ):
        raise ProviderError("Provider transaction released lock directory changed; preserved")
    return True


def _cleanup_abandoned_prelock_artifacts(
    target_root: Path,
    *,
    catalog: dict[str, Any],
    lock: dict[str, Any],
    compatibility: dict[str, Any],
    specs: list[ProviderSpec],
    skills: list[dict[str, str]],
) -> list[str]:
    """Remove only dead, self-identifying pre-lock or committed transaction debris."""

    managed_root = target_root / MANAGED_DIRECTORY
    if not managed_root.is_dir() or _is_indirect(managed_root):
        return []
    cleaned: list[str] = _resume_claimed_transaction_cleanups(managed_root)
    for transaction_root in managed_root.glob(".transaction-*"):
        if _is_indirect(transaction_root) or not transaction_root.is_dir():
            continue
        marker_path = transaction_root / TRANSACTION_MARKER
        secondary_marker_path = transaction_root / TRANSACTION_JOURNAL_SECONDARY
        if not _lexists(marker_path) and not _lexists(secondary_marker_path):
            continue
        if (
            (_lexists(marker_path) and (_is_indirect(marker_path) or not marker_path.is_file()))
            or (
                _lexists(secondary_marker_path)
                and (_is_indirect(secondary_marker_path) or not secondary_marker_path.is_file())
            )
        ):
            continue
        try:
            marker = _load_json(marker_path, "orphan Provider transaction")
        except ProviderError:
            continue
        _assert_supported_legacy_selection(marker)
        transaction_id = str(marker.get("transaction_id") or "")
        if (
            not re.fullmatch(r"[0-9a-f]{32}", transaction_id)
            or transaction_root.name != f".transaction-{transaction_id[:12]}"
            or Path(os.path.abspath(str(marker.get("transaction_root") or ""))) != Path(os.path.abspath(transaction_root))
            or Path(os.path.abspath(str(marker.get("target_root") or ""))) != Path(os.path.abspath(target_root))
        ):
            continue
        cleanup_in_progress = marker.get("state") == "cleanup-started"
        _validate_transaction_cache_stage(
            transaction_root,
            marker,
            lock,
            allow_cleanup_progress=cleanup_in_progress,
        )
        if cleanup_in_progress:
            if not _transaction_payload_cleanup_matches(
                transaction_root,
                marker.get("transaction_payload_identity"),
            ):
                raise ProviderError("Provider transaction cleanup progress changed; preserved")
        else:
            _validate_transaction_payload_identity(transaction_root, marker)
        retained_record = marker.get("retained_restore")
        immutable_owner = marker.get("immutable_owner")
        abandoned_identity_fields = (
            "transaction_id",
            "target_root",
            "transaction_root",
            "transaction_root_identity",
            "lock_root_identity",
            "lock_nonce",
            "owner_pid",
            "owner_process_start_identity",
            "journal_slot_identities",
        )
        if (
            marker.get("state") == "abandoned-private-staging"
            and marker.get("operation_kind") == "retained-generation-restore"
            and isinstance(retained_record, dict)
            and retained_record.get("phase") == "abandoned-precommit"
            and isinstance(immutable_owner, dict)
            and immutable_owner.get("schema_version") == "wuyong-provider-install-owner/v1"
            and all(
                immutable_owner.get(field) == marker.get(field)
                for field in abandoned_identity_fields
            )
        ):
            # The exact canonical lock was already released before this
            # durable state was published.  Its private output remains a
            # diagnostic only: never delete it and never treat its original
            # (possibly still-running) owner process as a current lock claim.
            continue
        if (
            marker.get("state") == "abandoned-provider-verification"
            and isinstance(marker.get("provider_verification_intent"), dict)
            and marker["provider_verification_intent"].get("phase")
            == "abandoned-interrupted-output"
            and isinstance(immutable_owner, dict)
            and immutable_owner.get("schema_version") == "wuyong-provider-install-owner/v1"
            and all(
                immutable_owner.get(field) == marker.get(field)
                for field in abandoned_identity_fields
            )
        ):
            _validate_interrupted_provider_verification_output(transaction_root, marker)
            _validate_abandoned_verification_failure_receipts(
                transaction_root,
                managed_root,
                marker,
            )
            released_lock = transaction_root / "released-install-lock"
            _released_lock_owner(
                released_lock,
                transaction_id=transaction_id,
                lock_nonce=str(marker.get("lock_nonce") or ""),
                transaction_root=transaction_root,
            )
            _remove_unused_post_commit_verification(transaction_root, marker)
            continue
        if _released_unclaimed_provider_stage_is_diagnostic(
            transaction_root, managed_root, marker, specs,
        ):
            continue
        owner_pid = marker.get("owner_pid")
        owner_identity = marker.get("owner_process_start_identity")
        if not isinstance(owner_pid, int) or not isinstance(owner_identity, str):
            continue
        process_status, observed_identity = _inspect_process_start_identity(owner_pid)
        if process_status == "unavailable":
            raise ProviderError("pre-lock Provider transaction owner process identity cannot be inspected safely")
        if process_status == "present" and observed_identity == owner_identity:
            raise ProviderError(f"another Provider installation transaction is acquiring its lock: {transaction_root}")
        entries = {child.name for child in transaction_root.iterdir()}
        prelock_entries = {TRANSACTION_MARKER, TRANSACTION_JOURNAL_SECONDARY, "lock-candidate"}
        prelock_temp_prefix = f".{TRANSACTION_MARKER}."
        is_prelock = marker.get("state") == "begun" and all(
            name in prelock_entries or (name.startswith(prelock_temp_prefix) and name.endswith(".tmp"))
            for name in entries
        )
        local_lock_candidate = transaction_root / "lock-candidate"
        if is_prelock and _lexists(local_lock_candidate):
            if _is_indirect(local_lock_candidate) or not local_lock_candidate.is_dir():
                is_prelock = False
            else:
                candidate_names = {child.name for child in local_lock_candidate.iterdir()}
                if candidate_names != {TRANSACTION_OWNER}:
                    is_prelock = False
                else:
                    candidate_owner_path = local_lock_candidate / TRANSACTION_OWNER
                    if _is_indirect(candidate_owner_path) or not candidate_owner_path.is_file():
                        is_prelock = False
                    else:
                        candidate_owner = _load_json(candidate_owner_path, "pre-lock Provider owner")
                        if (
                            candidate_owner != marker.get("immutable_owner")
                            or candidate_owner.get("schema_version") != "wuyong-provider-install-owner/v1"
                            or any(candidate_owner.get(field) != marker.get(field) for field in (
                                "transaction_id", "target_root", "transaction_root", "lock_nonce",
                                "owner_pid", "owner_process_start_identity", "transaction_root_identity", "lock_root_identity", "journal_slot_identities", "legacy_selected_provider_ids",
                                "legacy_selection_is_default",
                            ))
                        ):
                            is_prelock = False
            if not is_prelock:
                raise ProviderError("pre-lock Provider candidate identity cannot be proven; preserved")
        if is_prelock:
            # A dead PID plus a self-described directory is not deletion
            # authority.  This orphan does not own the canonical lock and is
            # conservatively preserved without blocking a new transaction.
            continue
        released_lock = transaction_root / "released-install-lock"
        released_owner = released_lock / TRANSACTION_OWNER
        released_payload: dict[str, Any] = {}
        if _lexists(released_lock):
            if (
                _is_indirect(released_lock)
                or not released_lock.is_dir()
                or {child.name for child in released_lock.iterdir()} != {TRANSACTION_OWNER}
                or _is_indirect(released_owner)
                or not released_owner.is_file()
            ):
                raise ProviderError("committed Provider transaction released lock identity is invalid; preserved")
            released_payload = _load_json(released_owner, "committed released Provider lock")
        if cleanup_in_progress:
            if not released_payload:
                raise ProviderError(
                    "Provider transaction cleanup has no durable released-lock owner; preserved"
                )
            _released_lock_owner(
                released_lock,
                transaction_id=transaction_id,
                lock_nonce=str(marker.get("lock_nonce") or ""),
                transaction_root=transaction_root,
            )
            migrated = _migrate_pre_verification_output_diagnostic(
                transaction_root,
                marker,
                specs,
            )
            if migrated is not None:
                _validate_interrupted_provider_verification_output(
                    transaction_root,
                    migrated,
                )
                continue
            _remove_transaction_tree_exact(transaction_root, marker, lock)
            cleaned.append(transaction_id)
            continue
        is_committed = bool(released_payload) and _published_installation_is_complete(
            target_root,
            transaction_id=transaction_id,
            catalog=catalog,
            lock=lock,
            compatibility=compatibility,
            specs=specs,
            skills=skills,
            legacy_owner=released_payload,
        )
        claims = marker.get("legacy_claims")
        is_legacy_committed = bool(released_payload) and isinstance(claims, list) and _published_legacy_installation_is_complete(
            target_root,
            transaction_id=transaction_id,
            lock_nonce=str(marker.get("lock_nonce") or ""),
            owner=released_payload,
            claims=claims,
        )
        if is_committed or is_legacy_committed:
            allowed_committed_entries = {
                TRANSACTION_MARKER,
                TRANSACTION_JOURNAL_SECONDARY,
                "backup",
                "cache-view",
                "cache-view-stage",
                "failed-new",
                "identity-metadata",
                "legacy-stage",
                "post-commit-verification",
                "previous-install-candidate",
                "retained-current-snapshot",
                "retained-restore-stage",
                "released-install-lock",
                "s",
                "skill-stage",
            }
            unknown = {name for name in entries if name not in allowed_committed_entries}
            if unknown:
                raise ProviderError(
                    "committed Provider transaction debris contains unknown entries; preserved: "
                    + ", ".join(sorted(unknown))
                )
            if (
                _is_indirect(released_lock)
                or not released_lock.is_dir()
                or _is_indirect(released_owner)
                or not released_owner.is_file()
                or {child.name for child in released_lock.iterdir()} != {TRANSACTION_OWNER}
            ):
                raise ProviderError("committed Provider transaction released lock identity is invalid; preserved")
            if (
                released_payload.get("schema_version") != "wuyong-provider-install-owner/v1"
                or any(released_payload.get(field) != marker.get(field) for field in (
                    "transaction_id", "target_root", "transaction_root", "lock_nonce",
                    "owner_pid", "owner_process_start_identity", "transaction_root_identity", "lock_root_identity", "journal_slot_identities", "legacy_selected_provider_ids",
                    "legacy_selection_is_default",
                ))
            ):
                raise ProviderError("committed released Provider lock ownership changed; preserved")
        if not is_prelock and not is_committed and not is_legacy_committed:
            continue
        _remove_transaction_tree_exact(transaction_root, marker, lock)
        cleaned.append(transaction_id)
    return cleaned


def _legacy_private_stage_matches_durable_identity(
    transaction_root: Path,
    marker: dict[str, Any],
) -> tuple[bool, str]:
    """Preflight an interrupted legacy command without granting new ownership.

    A child installer can be terminated while it is filling its private
    staging directory.  The last durable journal then describes the empty
    pre-command directory, not the partial output.  Such output must be
    preserved, but it must not strand the canonical installation lock.
    """

    active = marker.get("legacy_stage_active")
    if not isinstance(active, dict):
        return True, ""
    provider_id = str(active.get("provider_id") or "")
    path = transaction_root / "legacy-stage" / provider_id
    expected = active.get("cleanup_identity")
    if (
        not provider_id
        or Path(provider_id).name != provider_id
        or Path(str(active.get("path") or "")) != path
        or not isinstance(expected, dict)
    ):
        return False, "legacy Provider private staging record is malformed"
    try:
        if not _lexists(path):
            return False, "legacy Provider private staging disappeared"
        if _tree_cleanup_identity(path) != expected:
            return False, "legacy Provider private staging contains interrupted output"
    except (OSError, ProviderError) as exc:
        return False, f"legacy Provider private staging cannot be proven: {exc}"
    return True, ""


def _restore_interrupted_installation(
    target_root: Path,
    *,
    catalog: dict[str, Any],
    lock: dict[str, Any],
    compatibility: dict[str, Any],
    specs: list[ProviderSpec],
    skills: list[dict[str, str]],
) -> dict[str, Any] | None:
    """Recover only a dead, identity-bound transaction; preserve ambiguity."""

    _assert_plain_existing_ancestry(target_root, "Skill install root")
    if _lexists(target_root) and (_is_indirect(target_root) or not target_root.is_dir()):
        raise ProviderError(f"Skill install root is not a plain directory: {target_root}")
    managed_root = target_root / MANAGED_DIRECTORY
    if _lexists(managed_root) and (_is_indirect(managed_root) or not managed_root.is_dir()):
        raise ProviderError(f"managed Provider root is not a plain directory: {managed_root}")
    for child_name in ("providers", "metadata", "archify"):
        child = managed_root / child_name
        _assert_plain_existing_ancestry(child, f"managed Provider {child_name}")
        if _lexists(child) and (_is_indirect(child) or not child.is_dir()):
            raise ProviderError(f"managed Provider {child_name} is indirect or has the wrong type: {child}")
    lock_root = managed_root / INSTALL_LOCK
    if not _lexists(lock_root):
        cleaned = _cleanup_abandoned_prelock_artifacts(
            target_root,
            catalog=catalog,
            lock=lock,
            compatibility=compatibility,
            specs=specs,
            skills=skills,
        )
        if cleaned:
            legacy_receipt = managed_root / LEGACY_INSTALL_RECEIPT
            if legacy_receipt.is_file() and not _is_indirect(legacy_receipt):
                payload = _load_json(legacy_receipt, "cleaned legacy Provider commit receipt")
                installation_id = str(payload.get("installation_id") or "")
                if installation_id in cleaned:
                    return {
                        "status": "finalized-legacy-committed",
                        "transaction_id": installation_id,
                        "state": "lock-released",
                        "restored_previous": False,
                    }
        return None
    if _is_indirect(lock_root) or not lock_root.is_dir():
        raise ProviderError(f"existing Provider transaction lock is not a plain directory: {lock_root}")
    owner_path = lock_root / TRANSACTION_OWNER
    if not owner_path.is_file() or _is_indirect(owner_path):
        raise ProviderError("existing Provider transaction lock has no verifiable owner journal")
    if {child.name for child in lock_root.iterdir()} != {TRANSACTION_OWNER}:
        raise ProviderError("existing Provider transaction lock contains unknown entries")
    owner = _load_json(owner_path, "Provider transaction owner journal")
    if owner.get("schema_version") != "wuyong-provider-install-owner/v1":
        raise ProviderError("existing Provider transaction owner schema is unsupported")
    transaction_id = str(owner.get("transaction_id") or "")
    if not re.fullmatch(r"[0-9a-f]{32}", transaction_id):
        raise ProviderError("existing Provider transaction identity is malformed")
    transaction_root = managed_root / f".transaction-{transaction_id[:12]}"
    if Path(os.path.abspath(str(owner.get("transaction_root") or ""))) != Path(os.path.abspath(transaction_root)):
        raise ProviderError("existing Provider transaction journal points outside its canonical directory")
    if Path(os.path.abspath(str(owner.get("target_root") or ""))) != Path(os.path.abspath(target_root)):
        raise ProviderError("existing Provider transaction journal target does not match this install root")
    marker_path = transaction_root / TRANSACTION_MARKER
    if not transaction_root.is_dir() or _is_indirect(transaction_root) or not marker_path.is_file() or _is_indirect(marker_path):
        raise ProviderError("existing Provider transaction directory or marker is missing/indirect")
    marker = _load_json(marker_path, "Provider transaction journal")
    allowed_transaction_entries = {
        TRANSACTION_MARKER,
        TRANSACTION_JOURNAL_SECONDARY,
        "backup",
        "cache-view",
        "cache-view-stage",
        "failed-new",
        "failure-receipt.json",
        "runtime-candidate.json",
        "receipt-candidate.json",
        "legacy-receipt-candidate.json",
        "identity-metadata",
        "legacy-stage",
        "post-commit-verification",
        "previous-install-candidate",
        "retained-current-snapshot",
        "retained-restore-stage",
        "released-install-lock",
        "s",
        "skill-stage",
    }
    unknown_transaction_entries = {
        child.name
        for child in transaction_root.iterdir()
        if child.name not in allowed_transaction_entries
    }
    if unknown_transaction_entries:
        raise ProviderError(
            "existing Provider transaction contains unknown entries: "
            + ", ".join(sorted(unknown_transaction_entries))
        )
    identity_fields = (
        "transaction_id",
        "target_root",
        "transaction_root",
        "transaction_root_identity",
        "lock_root_identity",
        "lock_nonce",
        "owner_pid",
        "owner_process_start_identity",
        "journal_slot_identities",
        "legacy_selected_provider_ids",
        "legacy_selection_is_default",
    )
    if any(owner.get(field) != marker.get(field) for field in identity_fields):
        raise ProviderError("Provider transaction owner and transaction journals disagree")
    if owner != marker.get("immutable_owner"):
        raise ProviderError("Provider transaction immutable owner content changed")
    _assert_supported_legacy_selection(owner)
    state_name = str(marker.get("state") or "")
    if state_name not in _TRANSACTION_STATES:
        raise ProviderError("Provider transaction journal state is unsupported")
    # These publication candidates are excluded from the payload tree digest.
    # Prove their registered identities before any recovery branch can publish
    # a journal or preserve an abandoned verification transaction.
    for candidate_name, identity_field in (
        ("runtime-candidate.json", "runtime_target_identity"),
        ("receipt-candidate.json", "receipt_target_identity"),
    ):
        candidate = transaction_root / candidate_name
        if _lexists(candidate):
            expected_identity = marker.get(identity_field)
            if (
                not isinstance(expected_identity, dict)
                or _provider_cache.regular_file_cleanup_identity(candidate) != expected_identity
            ):
                raise ProviderError(f"Provider transaction {candidate_name} changed before recovery")
    cleanup_in_progress = state_name == "cleanup-started"
    _validate_transaction_cache_stage(
        transaction_root,
        marker,
        lock,
        allow_cleanup_progress=cleanup_in_progress,
    )
    if cleanup_in_progress:
        if not _transaction_payload_cleanup_matches(
            transaction_root,
            marker.get("transaction_payload_identity"),
        ):
            raise ProviderError("Provider transaction cleanup progress changed; preserved")
    else:
        _validate_transaction_payload_identity(transaction_root, marker)
    owner_pid = marker.get("owner_pid")
    owner_identity = marker.get("owner_process_start_identity")
    if not isinstance(owner_pid, int) or not isinstance(owner_identity, str) or not owner_identity:
        raise ProviderError("Provider transaction process identity is malformed")
    process_status, observed_identity = _inspect_process_start_identity(owner_pid)
    if process_status == "unavailable":
        raise ProviderError("Provider transaction owner process identity cannot be inspected safely")
    if process_status == "present" and observed_identity == owner_identity:
        raise ProviderError(f"another Provider installation transaction is active: {lock_root}")

    verification_intent = marker.get("provider_verification_intent")
    if (
        state_name == "providers-staged"
        and isinstance(verification_intent, dict)
        and verification_intent.get("phase") in {"ready", "running", "process-closed"}
    ):
        process_summary = _close_interrupted_provider_verification_process(
            verification_intent,
        )
        verification_summary = _validate_interrupted_provider_verification_output(
            transaction_root,
            marker,
        )
        verification_summary.update(process_summary)
        interrupted_intent = dict(verification_intent)
        interrupted_intent.update(
            {
                "phase": "abandoned-interrupted-output",
                "diagnostic": verification_summary,
            }
        )

        def advance_failure_receipt(extra: dict[str, Any]) -> dict[str, Any]:
            current = _load_json(
                marker_path,
                "interrupted Provider failure receipt journal",
            )
            current.update(extra)
            current["updated_at"] = _utc_now()
            _write_json_atomic_replace(marker_path, current)
            return _load_json(
                marker_path,
                "interrupted Provider failure receipt journal",
            )

        marker, _failure_receipt = _ensure_abandoned_verification_failure_receipts(
            transaction_root=transaction_root,
            managed_root=managed_root,
            target_root=target_root,
            transaction_id=transaction_id,
            provider_id=str(verification_intent.get("provider_id") or ""),
            diagnostic=verification_summary,
            error="Provider verification process ended before its result was recorded",
            marker=marker,
            advance=advance_failure_receipt,
        )
        marker = dict(marker)
        marker.update(
            {
                "state": "abandoned-provider-verification",
                "provider_verification_intent": interrupted_intent,
                "abandoned_reason": "Provider verification process ended before its result was recorded",
                "updated_at": _utc_now(),
            }
        )
        _write_json_atomic_replace(marker_path, marker)
        marker = _load_json(marker_path, "abandoned Provider verification journal")
        released = transaction_root / "released-install-lock"
        if _lexists(released):
            raise ProviderError("abandoned Provider verification released-lock target already exists")
        _release_install_lock_exact(lock_root, released, marker)
        return {
            "status": "abandoned-provider-verification",
            "transaction_id": transaction_id,
            "state": state_name,
            "restored_previous": False,
            "diagnostic": verification_summary,
        }

    committed_receipt = _published_installation_is_complete(
        target_root,
        transaction_id=transaction_id,
        catalog=catalog,
        lock=lock,
        compatibility=compatibility,
        specs=specs,
        skills=skills,
        legacy_owner=owner,
    )

    allowed_legacy_targets = owner.get("legacy_targets")
    if not isinstance(allowed_legacy_targets, dict):
        raise ProviderError("Provider transaction owner has no fixed legacy target set")

    # Prove every legacy target from its durable nonce + filesystem identity
    # before touching any managed Provider or Skill state.
    legacy_ownership: list[tuple[_InstallTargetOwnership, dict[str, Any]]] = []
    legacy_candidates: list[tuple[Path, Path, dict[str, Any]]] = []
    claims = marker.get("legacy_claims")
    if not isinstance(claims, list):
        raise ProviderError("Provider transaction legacy claim journal is malformed")
    legacy_committed_receipt = _published_legacy_installation_is_complete(
        target_root,
        transaction_id=transaction_id,
        lock_nonce=str(owner.get("lock_nonce") or ""),
        owner=owner,
        claims=claims,
    )
    commit_states = {
        "provider-commit-started",
        "backup-root-ready",
        "metadata-candidate-ready",
        "provider-ready-to-move",
        "provider-moved-before-receipt",
        "runtime-candidate-ready",
        "runtime-write-ready",
        "provider-committed",
        "skill-commit-started",
        "skills-committed",
        "cross-verified",
        "snapshot-promotion-started",
        "snapshot-old-backed-up",
        "snapshot-promoted",
        "receipt-published",
        "receipt-candidate-ready",
    }
    legacy_stage_matches, legacy_stage_problem = _legacy_private_stage_matches_durable_identity(
        transaction_root,
        marker,
    )
    for row in claims:
        if not isinstance(row, dict):
            raise ProviderError("Provider transaction legacy claim row is malformed")
        provider_id = str(row.get("provider_id") or "")
        target = Path(str(row.get("target") or "")).expanduser().absolute()
        expected_parent = Path(str(row.get("expected_parent") or "")).expanduser().absolute()
        candidate = Path(str(row.get("candidate") or "")).expanduser().absolute()
        nonce = str(row.get("nonce") or "")
        claim_state = str(row.get("state") or "claimed")
        fixed_target, fixed_parent = _validated_legacy_target(owner, provider_id)
        if (
            provider_id not in _legacy_adapters.TRUSTED_PROVIDER_IDS
            or target != fixed_target
            or expected_parent != fixed_parent
            or target.parent != expected_parent
            or candidate.parent != expected_parent
            or not re.fullmatch(r"[0-9a-f]{32}", nonce)
            or claim_state not in {"prepared", "candidate-ready", "claimed", "cleanup-started"}
        ):
            raise ProviderError("interrupted legacy Provider claim is outside its immutable target set")
        if _lexists(target):
            if _is_indirect(target) or not target.is_dir():
                raise ProviderError("interrupted legacy Provider target is indirect or has the wrong type")
            if (
                claim_state == "prepared"
                or not isinstance(row.get("device"), int)
                or not isinstance(row.get("inode"), int)
                or not isinstance(row.get("cleanup_identity"), dict)
            ):
                raise ProviderError("interrupted legacy Provider target lacks a durable pre-claim identity")
            ownership = _InstallTargetOwnership(
                provider_id=provider_id,
                target=target,
                expected_parent=expected_parent,
                nonce=nonce,
                device=int(row["device"]),
                inode=int(row["inode"]),
                transaction_id=transaction_id,
            )
            marker_present = ownership.marker.is_file() and not _is_indirect(ownership.marker)
            if marker_present:
                if not _install_ownership_matches(ownership):
                    raise ProviderError("interrupted legacy Provider ownership cannot be proven; target preserved")
                legacy_ownership.append((ownership, row["cleanup_identity"]))
            elif (
                not (committed_receipt or legacy_committed_receipt)
                or not isinstance(row.get("payload_identity"), dict)
                or row.get("payload_identity")
                != _filtered_tree_identity(target, {_legacy_adapters.INSTALL_TRANSACTION_MARKER})
            ):
                raise ProviderError("interrupted legacy Provider marker is missing before a proven commit")
        if _lexists(candidate):
            if _is_indirect(candidate) or not candidate.is_dir():
                raise ProviderError("interrupted legacy Provider claim candidate is indirect")
            candidate_marker = candidate / _legacy_adapters.INSTALL_TRANSACTION_MARKER
            candidate_payload = _load_json(candidate_marker, "legacy Provider claim candidate")
            if (
                claim_state == "prepared"
                or not isinstance(row.get("cleanup_identity"), dict)
                or _tree_cleanup_identity(candidate) != row.get("cleanup_identity")
                or candidate_payload.get("transaction_id") != transaction_id
                or candidate_payload.get("transaction_nonce") != nonce
                or candidate_payload.get("target") != str(target)
            ):
                raise ProviderError("interrupted legacy Provider claim candidate ownership cannot be proven")
            legacy_candidates.append((candidate, expected_parent, row["cleanup_identity"]))

    if (
        not legacy_stage_matches
        and not committed_receipt
        and not legacy_committed_receipt
        and state_name not in commit_states
    ):
        # Every external claim has now been validated read-only.  Publish the
        # cleanup intent before touching it; the partial private staging tree
        # itself is deliberately excluded and never becomes deletion
        # authority merely because the child process wrote it.
        _prevalidate_transaction_tree_exact(
            transaction_root,
            marker,
            lock,
            allow_interrupted_legacy_output=True,
        )
        marker = dict(marker)
        marker.update(
            {
                "state": "abandoned-private-staging-cleanup-started",
                "abandoned_reason": legacy_stage_problem,
                "updated_at": _utc_now(),
            }
        )
        _write_json_atomic_replace(transaction_root / TRANSACTION_MARKER, marker)
        for ownership, cleanup_identity in reversed(legacy_ownership):
            _remove_tree_exact_manifest(
                ownership.target,
                cleanup_identity,
                f"interrupted legacy Provider {ownership.provider_id}",
            )
        for candidate, expected_parent, cleanup_identity in reversed(legacy_candidates):
            if candidate.parent != expected_parent:
                raise ProviderError("interrupted legacy candidate escaped its fixed parent")
            _remove_tree_exact_manifest(candidate, cleanup_identity, "interrupted legacy Provider candidate")
        marker.update({"state": "abandoned-private-staging", "updated_at": _utc_now()})
        _write_json_atomic_replace(transaction_root / TRANSACTION_MARKER, marker)
        released = transaction_root / "released-install-lock"
        if _lexists(released):
            raise ProviderError("abandoned legacy transaction released-lock target already exists")
        raw_lock_identity = owner.get("lock_root_identity")
        if not isinstance(raw_lock_identity, list) or len(raw_lock_identity) != 2:
            raise ProviderError("abandoned legacy transaction lock has no durable directory identity")
        try:
            _provider_cache.claim_path_no_replace(
                lock_root,
                released,
                expected_source_identity=(int(raw_lock_identity[0]), int(raw_lock_identity[1])),
            )
        except (OSError, _provider_cache.CacheError) as exc:
            raise ProviderError(f"abandoned legacy transaction lock release failed safely: {exc}") from exc
        return {
            "status": "abandoned-private-staging",
            "transaction_id": transaction_id,
            "state": state_name,
            "restored_previous": False,
            "preserved_reason": legacy_stage_problem,
        }

    had_previous = marker.get("initial_installation_present") is True
    previous: dict[str, Any] | None = None
    snapshot = transaction_root / "previous-install-candidate"
    stable_snapshot = managed_root / PREVIOUS_INSTALL
    previous_snapshot_promoted = False
    if state_name in commit_states and had_previous:
        if snapshot.is_dir() and not _is_indirect(snapshot):
            previous = _load_previous_snapshot(
                snapshot, target_root, transaction_id, skills,
                recovery_cleanup_identity=marker.get("previous_snapshot_cleanup_identity"),
            )
        elif stable_snapshot.is_dir() and not _is_indirect(stable_snapshot):
            previous = _load_previous_snapshot(
                stable_snapshot, target_root, transaction_id, skills,
                recovery_cleanup_identity=marker.get("previous_snapshot_cleanup_identity"),
            )
            previous_snapshot_promoted = True
        else:
            raise ProviderError("interrupted transaction previous installation snapshot is missing")
    elif state_name in commit_states and snapshot.exists():
        raise ProviderError("interrupted first-install transaction has an unexpected previous snapshot")

    provider_claim_rows = marker.get("provider_claims")
    if not isinstance(provider_claim_rows, list):
        raise ProviderError("Provider transaction Provider claim journal is malformed")
    provider_claims: dict[str, dict[str, Any]] = {}
    for row in provider_claim_rows:
        if not isinstance(row, dict):
            raise ProviderError("Provider transaction Provider claim row is malformed")
        provider_id = str(row.get("provider_id") or "")
        spec = next((item for item in specs if item.provider_id == provider_id), None)
        expected_target = _provider_target(managed_root, spec) if spec else None
        identity = row.get("payload_identity")
        if (
            spec is None
            or Path(str(row.get("target") or "")) != expected_target
            or not isinstance(identity, dict)
            or not isinstance(row.get("target_cleanup_identity"), dict)
            or not isinstance(row.get("stage_cleanup_identity"), dict)
            or provider_id in provider_claims
        ):
            raise ProviderError("Provider transaction Provider claim is malformed or outside its fixed target")
        provider_claims[provider_id] = row

    skill_claim_rows = marker.get("skill_claims", [])
    if not isinstance(skill_claim_rows, list):
        raise ProviderError("Provider transaction Skill claim journal is malformed")
    skill_claims = {
        str(row.get("name") or ""): row
        for row in skill_claim_rows
        if isinstance(row, dict) and row.get("name")
    }
    if len(skill_claims) != len(skill_claim_rows):
        raise ProviderError("Provider transaction Skill claims are malformed or duplicated")

    # No rollback mutation may begin until every visible target that the
    # recovery could remove or replace has been validated.  The mutation
    # pass below repeats its local checks to detect races, but it never uses a
    # later discovery to authorize an earlier destructive action.
    if not committed_receipt and not legacy_committed_receipt and state_name in commit_states:
        previous_provider_rows = {str(row["id"]): row for row in (previous or {}).get("providers", [])}
        for spec in specs:
            provider_id = spec.provider_id
            target = _provider_target(managed_root, spec)
            old = previous_provider_rows.get(provider_id)
            if not _lexists(target):
                continue
            if _is_indirect(target) or not target.is_dir():
                raise ProviderError(f"interrupted Provider target is indirect or invalid: {provider_id}")
            if old and _tree_identity(target) == old["identity"]:
                continue
            claim = provider_claims.get(provider_id)
            cleanup_identity = claim.get("target_cleanup_identity") if claim else None
            directory_identity = claim.get("target_directory_identity") if claim else None
            if (
                claim is None
                or claim.get("payload_identity") != _provider_payload_identity(target)
                or not isinstance(cleanup_identity, dict)
                or _tree_cleanup_identity(target) != cleanup_identity
                or not isinstance(directory_identity, list)
                or len(directory_identity) != 2
                or _path_identity(target) != (int(directory_identity[0]), int(directory_identity[1]))
            ):
                raise ProviderError(f"interrupted Provider target ownership is ambiguous: {provider_id}")

        skill_commit_states = {
            "skill-commit-started",
            "skills-committed",
            "cross-verified",
            "snapshot-promotion-started",
            "snapshot-old-backed-up",
            "snapshot-promoted",
            "receipt-candidate-ready",
            "receipt-published",
        }
        if state_name in skill_commit_states:
            previous_skill_rows = {str(row["name"]): row for row in (previous or {}).get("skills", [])}
            for skill in skills:
                name = skill["name"]
                target = target_root / name
                old = previous_skill_rows.get(name)
                if not _lexists(target):
                    continue
                old_matches = False
                if old and old.get("kind") == "repository-symlink" and target.is_symlink():
                    old_matches = str(target.resolve(strict=True)) == str(old.get("link_source") or "")
                elif old and old.get("kind") == "directory" and not _is_indirect(target) and target.is_dir():
                    old_matches = _tree_identity(target) == old.get("identity")
                if old_matches:
                    continue
                claim = skill_claims.get(name)
                if (
                    claim
                    and claim.get("kind") != "symlink-transaction"
                    and not _is_indirect(target)
                    and target.is_dir()
                    and isinstance(claim.get("cleanup_identity"), dict)
                    and _tree_cleanup_identity(target) == claim["cleanup_identity"]
                ):
                    continue
                raise ProviderError(f"interrupted Skill target ownership is ambiguous: {name}")

        runtime_path = managed_root / RUNTIME_MANIFEST
        receipt_path = managed_root / INSTALL_RECEIPT
        for target, label in ((runtime_path, "runtime"), (receipt_path, "receipt")):
            if not _lexists(target):
                continue
            if _is_indirect(target) or not target.is_file():
                raise ProviderError(f"interrupted {label} target is indirect or has the wrong type")
            current = _load_json(target, f"interrupted {label} preflight")
            previous_matches = bool(
                previous
                and current.get("installation_id") == previous["previous_installation_id"]
                and target.stat().st_size == int(previous[f"{label}_bytes"])
                and _file_sha256(target) == str(previous[f"{label}_sha256"])
            )
            if previous_matches:
                continue
            durable = marker.get(f"{label}_target_identity")
            if (
                current.get("installation_id") != transaction_id
                or not isinstance(durable, dict)
                or _provider_cache.regular_file_cleanup_identity(target) != durable
            ):
                raise ProviderError(f"interrupted {label} ownership is ambiguous")

        metadata_root = managed_root / "metadata"
        if _lexists(metadata_root):
            if _is_indirect(metadata_root) or not metadata_root.is_dir():
                raise ProviderError("interrupted Provider metadata is indirect or invalid")
            previous_metadata_matches = bool(
                previous
                and _tree_cleanup_identity(metadata_root) == previous["metadata_cleanup_identity"]
            )
            if not previous_metadata_matches:
                durable_metadata = marker.get("metadata_target_cleanup_identity")
                if (
                    not isinstance(durable_metadata, dict)
                    or _tree_cleanup_identity(metadata_root) != durable_metadata
                ):
                    raise ProviderError("interrupted Provider metadata ownership is ambiguous")

        older_snapshot = transaction_root / "backup" / "previous-install-generation"
        if previous_snapshot_promoted:
            promoted_identity = marker.get("previous_snapshot_cleanup_identity")
            if not isinstance(promoted_identity, dict):
                raise ProviderError("interrupted promoted previous snapshot ownership is ambiguous")
            _restored_sources, promoted_identity = _previous_snapshot_recovery_identity(
                stable_snapshot, target_root, promoted_identity, skills,
            )
        if _lexists(older_snapshot):
            older_identity = marker.get("old_previous_snapshot_cleanup_identity")
            if (
                _is_indirect(older_snapshot)
                or not older_snapshot.is_dir()
                or not isinstance(older_identity, dict)
                or _tree_cleanup_identity(older_snapshot) != older_identity
            ):
                raise ProviderError("older previous-install generation identity is ambiguous")

        if not _transaction_payload_cleanup_matches(
            transaction_root,
            marker.get("transaction_payload_identity"),
        ):
            raise ProviderError("Provider transaction contains an unregistered payload before recovery")
        _prevalidate_transaction_tree_exact(
            transaction_root,
            marker,
            lock,
            allow_cleanup_progress=cleanup_in_progress,
            recovery_snapshot_skills=skills,
        )

    if committed_receipt or legacy_committed_receipt:
        # Commit finalization also removes transaction-private stages.  Prove
        # the entire cleanup inventory before removing the first legacy marker
        # or moving the install lock.
        _prevalidate_transaction_tree_exact(transaction_root, marker, lock)
        legacy_context = _legacy_adapters.BootstrapContext(
            codex_home=Path(str(owner.get("legacy_codex_home") or "")),
            home=Path(str(owner.get("legacy_home") or "")),
            platform=str(owner.get("legacy_platform") or ""),
            scope="codex-home",
        )
        legacy_adapter = _legacy_adapters.LegacyProviderAdapter(_legacy_adapters.load_manifest(), legacy_context)
        for row in claims:
            provider_id = str(row.get("provider_id") or "")
            detected = legacy_adapter.detect(provider_id, offline=True)
            if detected.get("status") != "present" or detected.get("identity_status") != "verified":
                raise ProviderError(f"committed legacy Provider identity is not valid: {provider_id}")
        for ownership, cleanup_identity in legacy_ownership:
            try:
                _delete_tree_manifest_file(
                    ownership.target,
                    cleanup_identity,
                    _legacy_adapters.INSTALL_TRANSACTION_MARKER,
                    f"committed legacy Provider marker {ownership.provider_id}",
                )
            except OSError as exc:
                raise ProviderError(f"committed legacy Provider marker cleanup failed safely: {exc}") from exc
        released = transaction_root / "released-install-lock"
        _release_install_lock_exact(lock_root, released, marker)
        _remove_transaction_tree_exact(transaction_root, marker, lock)
        return {
            "status": "finalized-committed" if committed_receipt else "finalized-legacy-committed",
            "transaction_id": transaction_id,
            "state": state_name,
            "restored_previous": False,
        }

    if state_name not in commit_states:
        # Pre-commit recovery can still remove legacy claims and private
        # transaction state.  Validate every such path before the first
        # mutation, just as the commit-state rollback path does below.
        _prevalidate_transaction_tree_exact(
            transaction_root,
            marker,
            lock,
            allow_cleanup_progress=cleanup_in_progress,
        )

    if state_name in commit_states:
        previous_provider_rows = {str(row["id"]): row for row in (previous or {}).get("providers", [])}
        for spec in specs:
            provider_id = spec.provider_id
            target = _provider_target(managed_root, spec)
            old = previous_provider_rows.get(provider_id)
            if _lexists(target):
                if old and _tree_identity(target) == old["identity"]:
                    pass
                else:
                    claim = provider_claims.get(provider_id)
                    claimed_identity = claim.get("payload_identity") if claim else None
                    cleanup_identity = claim.get("target_cleanup_identity") if claim else None
                    target_directory_identity = claim.get("target_directory_identity") if claim else None
                    if (
                        claimed_identity != _provider_payload_identity(target)
                        or not isinstance(cleanup_identity, dict)
                        or _tree_cleanup_identity(target) != cleanup_identity
                        or not isinstance(target_directory_identity, list)
                        or len(target_directory_identity) != 2
                        or _path_identity(target)
                        != (int(target_directory_identity[0]), int(target_directory_identity[1]))
                    ):
                        raise ProviderError(f"interrupted Provider target ownership is ambiguous: {provider_id}")
                    _remove_tree_exact_manifest(target, cleanup_identity, f"interrupted Provider {provider_id}")
            if old and not _lexists(target):
                _restore_path_no_replace(
                    Path(old["source"]),
                    target,
                    f"interrupted Provider {provider_id}",
                    expected_tree=old["cleanup_identity"],
                )

        if state_name in {
            "skill-commit-started",
            "skills-committed",
            "cross-verified",
            "snapshot-promotion-started",
            "snapshot-old-backed-up",
            "snapshot-promoted",
            "receipt-candidate-ready",
            "receipt-published",
        }:
            previous_skill_rows = {str(row["name"]): row for row in (previous or {}).get("skills", [])}
            for skill in skills:
                name = skill["name"]
                target = target_root / name
                old = previous_skill_rows.get(name)
                old_matches = False
                if old and _lexists(target):
                    if old["kind"] == "directory" and target.is_dir() and not _is_indirect(target):
                        old_matches = _tree_identity(target) == old["identity"]
                    elif old["kind"] == "repository-symlink" and target.is_symlink():
                        old_matches = str(target.resolve(strict=True)) == old["link_source"]
                if _lexists(target) and not old_matches:
                    source = (ROOT / skill["path"]).resolve(strict=True)
                    claim = skill_claims.get(name)
                    if (
                        target.is_symlink()
                        and claim
                        and claim.get("kind") == "symlink-transaction"
                        and claim.get("link_source") == str(source)
                        and target.resolve(strict=True) == source
                        and _path_identity(target) == (int(claim.get("device", -1)), int(claim.get("inode", -1)))
                    ):
                        # Link deletion cannot be bound portably to an opened
                        # object.  Preserve it rather than deleting a
                        # same-name replacement during crash recovery.
                        raise ProviderError(f"interrupted Skill link cleanup is deferred safely: {name}")
                    elif (
                        target.is_dir()
                        and not _is_indirect(target)
                        and claim
                        and isinstance(claim.get("cleanup_identity"), dict)
                        and _tree_cleanup_identity(target) == claim["cleanup_identity"]
                    ):
                        _remove_tree_exact_manifest(
                            target,
                            claim["cleanup_identity"],
                            f"interrupted Skill {name}",
                        )
                    else:
                        raise ProviderError(f"interrupted Skill target ownership is ambiguous: {name}")
                if old and not _lexists(target):
                    if old["kind"] == "directory":
                        _restore_path_no_replace(
                            Path(old["source"]),
                            target,
                            f"interrupted Skill {name}",
                            expected_tree=old["cleanup_identity"],
                        )
                    else:
                        os.symlink(Path(old["link_source"]), target, target_is_directory=True)

        runtime_path = managed_root / RUNTIME_MANIFEST
        receipt_path = managed_root / INSTALL_RECEIPT
        metadata_root = managed_root / "metadata"
        if previous:
            for target, source, label in (
                (runtime_path, Path(previous["runtime_source"]), "runtime"),
                (receipt_path, Path(previous["receipt_source"]), "receipt"),
            ):
                expected_sha = str(previous[f"{label}_sha256"])
                expected_bytes = int(previous[f"{label}_bytes"])
                already_restored = False
                if target.is_file() and not _is_indirect(target):
                    current = _load_json(target, f"interrupted {label}")
                    if current.get("installation_id") not in {transaction_id, previous["previous_installation_id"]}:
                        raise ProviderError(f"interrupted {label} ownership is ambiguous")
                    already_restored = (
                        current.get("installation_id") == previous["previous_installation_id"]
                        and target.stat().st_size == expected_bytes
                        and _file_sha256(target) == expected_sha
                    )
                    if not already_restored:
                        durable = marker.get(f"{label}_target_identity")
                        if not isinstance(durable, dict):
                            raise ProviderError(f"interrupted {label} lacks durable cleanup identity")
                        _delete_file_from_durable_identity(target, durable, f"interrupted {label}")
                elif _lexists(target):
                    raise ProviderError(f"interrupted {label} target is indirect or has the wrong type")
                if not already_restored:
                    _restore_path_no_replace(
                        source,
                        target,
                        f"interrupted {label}",
                        expected_file=(
                            expected_bytes,
                            expected_sha,
                            int(previous[f"{label}_device"]),
                            int(previous[f"{label}_inode"]),
                        ),
                    )
            metadata_already_restored = False
            if _lexists(metadata_root):
                metadata_already_restored = (
                    not _is_indirect(metadata_root)
                    and metadata_root.is_dir()
                    and _tree_cleanup_identity(metadata_root) == previous["metadata_cleanup_identity"]
                )
                if not metadata_already_restored:
                    durable_metadata = marker.get("metadata_target_cleanup_identity")
                    if (
                        not isinstance(durable_metadata, dict)
                        or _tree_cleanup_identity(metadata_root) != durable_metadata
                    ):
                        raise ProviderError("interrupted Provider metadata ownership is ambiguous")
                    _remove_tree_exact_manifest(metadata_root, durable_metadata, "interrupted Provider metadata")
            if not metadata_already_restored:
                _restore_path_no_replace(
                    Path(previous["metadata_source"]),
                    metadata_root,
                    "interrupted Provider metadata",
                    expected_tree=previous["metadata_cleanup_identity"],
                )
        else:
            for target, label in ((runtime_path, "runtime"), (receipt_path, "receipt")):
                if target.is_file() and not _is_indirect(target):
                    current = _load_json(target, f"interrupted {label}")
                    if current.get("installation_id") != transaction_id:
                        raise ProviderError(f"interrupted {label} ownership is ambiguous")
                    durable = marker.get(f"{label}_target_identity")
                    if not isinstance(durable, dict):
                        raise ProviderError(f"interrupted {label} lacks durable cleanup identity")
                    _delete_file_from_durable_identity(target, durable, f"interrupted {label}")
                elif _lexists(target):
                    raise ProviderError(f"interrupted {label} is indirect or has the wrong type")
            if _lexists(metadata_root):
                expected = {CATALOG_PATH.name, LOCK_PATH.name, COMPATIBILITY_PATH.name}
                if _is_indirect(metadata_root) or {child.name for child in metadata_root.iterdir()} != expected:
                    raise ProviderError("interrupted Provider metadata ownership is ambiguous")
                observed = {
                    CATALOG_PATH.name: catalog,
                    LOCK_PATH.name: lock,
                    COMPATIBILITY_PATH.name: compatibility,
                }
                for name, payload in observed.items():
                    if _load_json(metadata_root / name, f"interrupted {name}") != payload:
                        raise ProviderError("interrupted Provider metadata content is ambiguous")
                durable_metadata = marker.get("metadata_target_cleanup_identity")
                if (
                    not isinstance(durable_metadata, dict)
                    or _tree_cleanup_identity(metadata_root) != durable_metadata
                ):
                    raise ProviderError("interrupted Provider metadata cleanup identity is ambiguous")
                _remove_tree_exact_manifest(metadata_root, durable_metadata, "interrupted Provider metadata")

        older_snapshot = transaction_root / "backup" / "previous-install-generation"
        if previous_snapshot_promoted:
            promoted_identity = marker.get("previous_snapshot_cleanup_identity")
            if not isinstance(promoted_identity, dict):
                raise ProviderError("interrupted promoted previous snapshot ownership is ambiguous")
            _restored_sources, promoted_identity = _previous_snapshot_recovery_identity(
                stable_snapshot, target_root, promoted_identity, skills,
            )
            _remove_tree_exact_manifest(
                stable_snapshot,
                promoted_identity,
                "interrupted promoted previous snapshot",
            )
        if older_snapshot.is_dir() and not _is_indirect(older_snapshot):
            if _lexists(stable_snapshot):
                raise ProviderError("cannot restore older previous-install generation over an ambiguous target")
            older_identity = marker.get("old_previous_snapshot_cleanup_identity")
            if not isinstance(older_identity, dict) or _tree_cleanup_identity(older_snapshot) != older_identity:
                raise ProviderError("older previous-install generation identity is ambiguous")
            _restore_path_no_replace(
                older_snapshot,
                stable_snapshot,
                "older previous-install generation",
                expected_tree=older_identity,
            )

    for ownership, cleanup_identity in reversed(legacy_ownership):
        _remove_tree_exact_manifest(
            ownership.target,
            cleanup_identity,
            f"interrupted legacy Provider {ownership.provider_id}",
        )
    for candidate, expected_parent, cleanup_identity in reversed(legacy_candidates):
        if candidate.parent != expected_parent:
            raise ProviderError("interrupted legacy candidate escaped its fixed parent")
        _remove_tree_exact_manifest(candidate, cleanup_identity, "interrupted legacy Provider candidate")

    # Transaction and lock roots were both identity-bound above.  Unknown
    # siblings under the managed root are deliberately untouched.
    released = transaction_root / "released-install-lock"
    if _lexists(released):
        raise ProviderError("stale transaction released-lock target already exists")
    # Recovery may only consume paths from the last durable payload list.  It
    # must not learn a file injected while targets were being restored.
    if not _transaction_payload_cleanup_matches(
        transaction_root,
        marker.get("transaction_payload_identity"),
    ):
        raise ProviderError("recovered Provider transaction contains an unregistered payload; preserved")
    marker["state"] = "cleanup-started"
    marker["updated_at"] = _utc_now()
    _write_json_atomic_replace(transaction_root / TRANSACTION_MARKER, marker)
    marker = _load_transaction_journal(
        transaction_root / TRANSACTION_MARKER,
        "recovered Provider transaction cleanup journal",
    )
    _release_install_lock_exact(lock_root, released, marker)
    _remove_transaction_tree_exact(transaction_root, marker, lock)
    return {"status": "recovered", "transaction_id": transaction_id, "state": state_name, "restored_previous": bool(previous)}


def _same_lock_noop(
    target_root: Path,
    *,
    catalog: dict[str, Any],
    lock: dict[str, Any],
    compatibility: dict[str, Any],
    specs: list[ProviderSpec],
    skills: list[dict[str, str]],
    scope: str,
    skip_legacy_providers: bool,
) -> dict[str, Any] | None:
    managed_root = target_root / MANAGED_DIRECTORY
    runtime_path = managed_root / RUNTIME_MANIFEST
    receipt_path = managed_root / INSTALL_RECEIPT
    if not runtime_path.is_file() or not receipt_path.is_file() or _is_indirect(runtime_path) or _is_indirect(receipt_path):
        return None
    report = _runtime_report(
        target_root,
        specs,
        catalog=catalog,
        lock=lock,
        compatibility=compatibility,
        execute_doctor=False,
    )
    if report.get("status") != "pass":
        return None
    receipt = _load_json(receipt_path, "existing Provider install receipt")
    runtime = _load_json(runtime_path, "existing Provider runtime")
    installation_id = str(runtime.get("installation_id") or "")
    if (
        receipt.get("schema_version") != "wuyong-provider-install-receipt/v1"
        or receipt.get("status") != "success"
        or not installation_id
        or receipt.get("installation_id") != installation_id
        or runtime.get("schema_version") != "wuyong-provider-runtime/v1"
        or runtime.get("catalog_digest") != _canonical_digest(catalog)
        or runtime.get("lock_digest") != _canonical_digest(lock)
        or runtime.get("compatibility_digest") != _canonical_digest(compatibility)
        or receipt.get("provider_group") != PROVIDER_GROUP
        or receipt.get("provider_install_order") != [spec.provider_id for spec in specs]
        or receipt.get("skill_install_started_after_provider_commit") is not True
        or receipt.get("global_side_effects") != []
        or receipt.get("transaction_cleanup")
        != _expected_transaction_cleanup_receipt(managed_root, installation_id)
    ):
        return None
    if not _committed_provider_rows_are_exact(
        target_root,
        transaction_id=installation_id,
        runtime=runtime,
        receipt=receipt,
        specs=specs,
    ):
        return None
    requested_names = [row["name"] for row in skills]
    installed_rows = receipt.get("skills")
    if not isinstance(installed_rows, list) or len(installed_rows) != len(skills):
        return None
    installed_names = [
        str(row.get("name") or "")
        for row in installed_rows
        if isinstance(row, dict)
    ]
    if installed_names != requested_names or len(set(installed_names)) != len(installed_names):
        return None
    for expected, observed in zip(skills, installed_rows):
        if (
            not isinstance(observed, dict)
            or any(observed.get(key) != value for key, value in expected.items())
            or observed.get("install_kind") not in {
                "copy-transaction",
                "copy-fallback-transaction",
                "symlink-transaction",
            }
        ):
            return None
    cross = receipt.get("cross_verification")
    if not isinstance(cross, dict) or cross.get("status") != ("pass" if skills else "not-requested"):
        return None
    for name in requested_names:
        target = target_root / name
        if not (target / "SKILL.md").is_file() or not (target / "VERSION").is_file() or not (target / "skill.capability.json").is_file():
            return None
        source = (ROOT / next(row["path"] for row in skills if row["name"] == name)).resolve(strict=True)
        if target.is_symlink():
            if target.resolve(strict=True) != source:
                return None
        else:
            marker = target / ".aiskill-managed.json"
            if not marker.is_file() or _is_indirect(marker):
                return None
            marker_payload = _load_json(marker, f"existing copied Skill marker {name}")
            source_identity = _skill_payload_identity(source)
            if marker_payload.get("source_identity") != source_identity or _skill_payload_identity(target) != source_identity:
                return None
    legacy = {"status": "skipped", "mode": "check", "providers": [], "exit_code": 0}
    if not skip_legacy_providers:
        legacy = _legacy_readonly_report(scope=scope, mode="check", offline=True)
        if int(legacy.get("exit_code", 1)) != 0:
            return None
    return {
        **receipt,
        "status": "success",
        "operation": "same-lock-no-op",
        "writes": [],
        "legacy_providers": legacy,
        "checked_at": _utc_now(),
    }


def _execute_install_transaction(
    transaction: InstallTransaction,
    args: argparse.Namespace,
    *,
    prepared: Path | None,
    offline_cache: Path | None,
    node: Path,
    path_budget: dict[str, Any],
) -> dict[str, Any]:
    transaction.path_budget_report = path_budget
    try:
        transaction.capture_previous_installation()
        transaction.stage_providers(prepared, offline_cache, node)
        transaction.verify_providers()
        transaction._journal_state("providers-verified")
        transaction._test_pause("providers-verified")
        if not args.skip_legacy_providers:
            transaction.ensure_legacy_providers(
                scope=args.scope,
                offline=bool(offline_cache),
            )
        transaction._journal_state("provider-commit-started")
        runtime = transaction.commit_providers()
        transaction._journal_state("provider-committed")
        transaction._test_pause("provider-committed")
        skill_kinds: dict[str, str] = {}
        if args.install_skills:
            skill_kinds = transaction.stage_skills()
            transaction._journal_state("skill-commit-started")
            transaction.commit_skills()
            transaction._journal_state("skills-committed")
        cross = transaction.cross_verify() if args.install_skills else {"status": "not-requested"}
        transaction._journal_state("cross-verified")
        return transaction.finish(runtime, cross, skill_kinds)
    except _ProviderVerificationAbandoned as exc:
        raise ProviderError(json.dumps(exc.report, ensure_ascii=False)) from exc
    except Exception as exc:
        try:
            failure = transaction.rollback(exc)
        except Exception as rollback_error:
            # A failed journal read or rollback must not replace the original
            # Provider error with an unstructured secondary exception.
            failure = {
                "schema_version": "wuyong-provider-install-failure/v1",
                "installation_id": transaction.transaction_id,
                "status": "rollback-incomplete",
                "target_root": str(transaction.target_root.resolve(strict=False)),
                "error": _bounded_failure_diagnostic(exc),
                "legacy_provider_rollback": dict(
                    getattr(transaction, "_rollback_result", None)
                    or {"status": "not-started", "attempt_count": 0, "providers": [], "problems": []}
                ),
                "rollback_problems": [_bounded_failure_diagnostic(rollback_error)],
                "failed_at": _utc_now(),
            }
        raise ProviderError(json.dumps(failure, ensure_ascii=False)) from exc


def install(
    args: argparse.Namespace,
    *,
    contracts: tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[ProviderSpec]] | None = None,
    snapshot_repository_contracts: tuple[Path, Path] | None = None,
) -> dict[str, Any]:
    target_root = _resolve_target_root(args.scope, args.target_root)
    if target_root is None:
        return {"status": "repo-scope-guidance", "provider_source": str(ROOT), "writes": []}
    _resume_retained_restore_without_contracts(target_root)
    catalog, lock, compatibility, specs = contracts if contracts is not None else load_contracts()
    prepared = Path(os.path.abspath(Path(args.prepared_provider_root).expanduser())) if args.prepared_provider_root else None
    offline_cache = Path(os.path.abspath(Path(args.offline_cache).expanduser())) if args.offline_cache else None
    for input_root, label in ((prepared, "prepared Provider root"), (offline_cache, "offline cache root")):
        if input_root is None:
            continue
        _assert_plain_existing_ancestry(input_root, label)
        if _is_indirect(input_root) or not input_root.is_dir():
            raise ProviderError(f"{label} is missing, indirect or has the wrong type: {input_root}")
    node, cache_manifest = _preflight(specs, lock=lock, prepared_root=prepared, offline_cache=offline_cache)
    path_budget = _preflight_windows_path_budget(
        target_root,
        specs,
        prepared_root=prepared,
        cache_manifest=cache_manifest,
    )
    skills = _parse_public_skills() if args.install_skills else []
    if args.install_skills and (
        not skills
        or len({row["name"] for row in skills}) != len(skills)
        or "wuyong-code-review" not in {row["name"] for row in skills}
    ):
        raise ProviderError(
            "standard install requires the canonical public Skill set without duplicates "
            "and including wuyong-code-review"
        )
    _restore_interrupted_installation(
        target_root,
        catalog=catalog,
        lock=lock,
        compatibility=compatibility,
        specs=specs,
        skills=skills,
    )
    abandoned_verifications = _abandoned_provider_verification_directories(
        target_root / MANAGED_DIRECTORY,
    )
    if len(abandoned_verifications) >= MAX_ABANDONED_PROVIDER_VERIFICATIONS:
        raise ProviderError(
            "Provider verification diagnostic capacity is exhausted; "
            f"manual cleanup is required before another install "
            f"({len(abandoned_verifications)}/{MAX_ABANDONED_PROVIDER_VERIFICATIONS})"
        )
    _preflight_target(target_root)
    if not (args.fail_at if os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1" else ""):
        no_op = _same_lock_noop(
            target_root,
            catalog=catalog,
            lock=lock,
            compatibility=compatibility,
            specs=specs,
            skills=skills,
            scope=args.scope,
            skip_legacy_providers=bool(args.skip_legacy_providers),
        )
        if no_op is not None:
            no_op["windows_path_budget"] = path_budget
            return no_op
    transaction = InstallTransaction(
        target_root,
        catalog,
        lock,
        compatibility,
        specs,
        skills,
        install_mode=args.install_mode,
        fail_at=args.fail_at if os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1" else "",
        snapshot_repository_contracts=snapshot_repository_contracts,
    )
    transaction._legacy_selected_provider_ids = (
        [] if bool(args.skip_legacy_providers) else list(_legacy_adapters.DEFAULT_PROVIDER_IDS)
    )
    transaction._legacy_selection_is_default = not bool(args.skip_legacy_providers)
    transaction.begin()
    return _execute_install_transaction(
        transaction,
        args,
        prepared=prepared,
        offline_cache=offline_cache,
        node=node,
        path_budget=path_budget,
    )


def plan(args: argparse.Namespace) -> dict[str, Any]:
    catalog, lock, _compatibility, specs = load_contracts()
    target = _resolve_target_root(args.scope, args.target_root)
    skills = _parse_public_skills() if args.install_skills else []
    legacy = (
        {"status": "skipped", "mode": "plan", "providers": [], "exit_code": 0}
        if bool(getattr(args, "skip_legacy_providers", False))
        else _legacy_readonly_report(scope=args.scope, mode="plan", offline=bool(getattr(args, "offline", False)))
    )
    return {
        "status": "blocked" if int(legacy.get("exit_code", 1)) != 0 else "dry-run",
        "writes": [],
        "provider_group": PROVIDER_GROUP,
        "provider_install_order": [
            {
                "id": spec.provider_id,
                "version": spec.version,
                "lock_id": spec.lock_id,
                "target": str(target / MANAGED_DIRECTORY) if target else "repo-scope-no-write",
            }
            for spec in specs
        ],
        "skill_install_after_all_provider_verification": True,
        "skills": [row["name"] for row in skills],
        "legacy_providers": legacy,
        "catalog_digest": _canonical_digest(catalog),
        "lock_digest": _canonical_digest(lock),
    }


def check(
    args: argparse.Namespace,
    *,
    doctor: bool,
    contracts: tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[ProviderSpec]] | None = None,
) -> dict[str, Any]:
    catalog, lock, compatibility, specs = contracts if contracts is not None else load_contracts()
    target = _resolve_target_root(args.scope, args.target_root)
    if target is None:
        return {"status": "repo-scope-guidance", "writes": []}
    report = _runtime_report(
        target,
        specs,
        catalog=catalog,
        lock=lock,
        compatibility=compatibility,
        execute_doctor=doctor,
    )
    legacy = (
        {"status": "skipped", "mode": "check", "providers": [], "exit_code": 0}
        if bool(getattr(args, "skip_legacy_providers", False))
        else _legacy_readonly_report(scope=args.scope, mode="check", offline=bool(getattr(args, "offline", False)))
    )
    report["legacy_providers"] = legacy
    if int(legacy.get("exit_code", 1)) != 0:
        report["status"] = "partial"
    if args.install_skills:
        expected = _parse_public_skills()
        installed = [row["name"] for row in expected if (target / row["name"] / "SKILL.md").is_file()]
        report["skills"] = {"expected": len(expected), "installed": len(installed), "names": installed}
        if len(installed) != len(expected):
            report["status"] = "partial"
    report["writes"] = []
    return report


def _resume_retained_restore_without_contracts(target_root: Path) -> dict[str, Any] | None:
    """Reconcile a retained restore before repository contracts are loaded."""

    managed_root = target_root / MANAGED_DIRECTORY
    lock_root = managed_root / INSTALL_LOCK
    if not _lexists(lock_root):
        return None
    if _is_indirect(lock_root) or not lock_root.is_dir():
        raise ProviderError("existing retained restore lock is indirect or invalid")
    owner_path = lock_root / TRANSACTION_OWNER
    if _is_indirect(owner_path) or not owner_path.is_file() or {child.name for child in lock_root.iterdir()} != {TRANSACTION_OWNER}:
        return None
    owner = _load_json(owner_path, "retained restore owner")
    transaction_id = str(owner.get("transaction_id") or "")
    if not re.fullmatch(r"[0-9a-f]{32}", transaction_id):
        return None
    transaction_root = managed_root / f".transaction-{transaction_id[:12]}"
    marker_path = transaction_root / TRANSACTION_MARKER
    if _is_indirect(transaction_root) or not transaction_root.is_dir() or _is_indirect(marker_path) or not marker_path.is_file():
        return None
    marker = _load_json(marker_path, "retained restore journal")
    operation_kind = str(marker.get("operation_kind") or "")
    if operation_kind not in {"retained-generation-restore", "candidate-activation"}:
        return None
    if owner != marker.get("immutable_owner"):
        raise ProviderError("retained restore owner and journal disagree")
    if Path(str(owner.get("target_root") or "")) != target_root:
        raise ProviderError("retained restore journal belongs to another target root")
    owner_pid = owner.get("owner_pid")
    owner_identity = owner.get("owner_process_start_identity")
    if not isinstance(owner_pid, int) or not isinstance(owner_identity, str):
        raise ProviderError("retained restore process identity is malformed")
    process_status, observed_identity = _inspect_process_start_identity(owner_pid)
    if process_status == "unavailable":
        raise ProviderError("retained restore owner process cannot be inspected safely")
    if process_status == "present" and observed_identity == owner_identity:
        raise ProviderError("retained restore is still active")
    if operation_kind == "candidate-activation":
        record = marker.get("contract_activation")
        if not isinstance(record, dict):
            raise ProviderError("candidate activation journal record is malformed")
        candidate_lock = record.get("candidate_lock")
        candidate_compatibility = record.get("candidate_compatibility")
        if not isinstance(candidate_lock, dict) or not isinstance(candidate_compatibility, dict):
            raise ProviderError("candidate activation contracts are missing from the journal")
        repository_catalog = _load_json(CATALOG_PATH, "Provider Catalog")
        candidate_specs = validate_contracts(repository_catalog, candidate_lock, candidate_compatibility)
        candidate_skills = _parse_public_skills()
        committed = _published_installation_is_complete(
            target_root,
            transaction_id=transaction_id,
            catalog=repository_catalog,
            lock=candidate_lock,
            compatibility=candidate_compatibility,
            specs=candidate_specs,
            skills=candidate_skills,
            legacy_owner=owner,
        )
        if committed:
            recovered = _restore_interrupted_installation(
                target_root,
                catalog=repository_catalog,
                lock=candidate_lock,
                compatibility=candidate_compatibility,
                specs=candidate_specs,
                skills=candidate_skills,
            )
            return {"status": "finalized-candidate-activation", "recovery": recovered}
        transaction = InstallTransaction(
            target_root,
            repository_catalog,
            candidate_lock,
            candidate_compatibility,
            candidate_specs,
            candidate_skills,
            install_mode="copy",
        )
        transaction.transaction_id = transaction_id
        transaction.transaction_root = transaction_root
        transaction.backup_root = transaction_root / "backup"
        transaction._lock_nonce = str(owner.get("lock_nonce") or "")
        transaction._begun = True
        transaction._prevalidate_contract_activation_rollback(marker)
        cleanup_identity = marker.get("contract_activation_cleanup_identity")
        for operation in reversed(record.get("operations") or []):
            target = Path(str(operation["target"]))
            backup = Path(str(operation["backup"]))
            desired = operation["desired"]
            current = operation["current"]
            if _path_matches_durable_identity(target, desired):
                _remove_path_from_durable_identity(target, desired, f"candidate repository contract {target.name}")
            if not _lexists(target) and _lexists(backup):
                _restore_path_no_replace(
                    backup,
                    target,
                    f"active repository contract {target.name}",
                    expected_file=(
                        int(current["bytes"]),
                        str(current["sha256"]),
                        int(current["device"]),
                        int(current["inode"]),
                    ),
                )
                if not isinstance(cleanup_identity, dict):
                    raise ProviderError("candidate activation stage has no durable cleanup identity")
                cleanup_identity = _cleanup_identity_without_subtree(
                    cleanup_identity,
                    f"backup/{target.name}",
                )
            if not _path_matches_durable_identity(target, current):
                raise ProviderError(f"active repository contract was not restored: {target}")
        record = dict(record)
        record["phase"] = "rolled-back"
        marker = dict(marker)
        marker["contract_activation"] = record
        marker["contract_activation_cleanup_identity"] = cleanup_identity
        _write_json_atomic_replace(marker_path, marker)
        marker = _load_json(marker_path, "candidate activation rollback journal")
        contract_root = Path(str(record.get("contract_root") or ""))
        if _lexists(contract_root):
            if not isinstance(cleanup_identity, dict):
                raise ProviderError("candidate activation stage has no durable cleanup identity")
            _remove_tree_exact_manifest(contract_root, cleanup_identity, "candidate activation stage")
        recovered = _restore_interrupted_installation(
            target_root,
            catalog=repository_catalog,
            lock=candidate_lock,
            compatibility=candidate_compatibility,
            specs=candidate_specs,
            skills=candidate_skills,
        )
        return {"status": "restored-candidate-activation", "recovery": recovered}

    record = marker.get("retained_restore")
    if not isinstance(record, dict):
        raise ProviderError("retained restore journal record is malformed")
    operations = record.get("operations")
    if not isinstance(operations, list) or any(not isinstance(row, dict) for row in operations):
        raise ProviderError("retained restore operation list is malformed")
    transaction = InstallTransaction(target_root, {}, {}, {}, [], _parse_public_skills(), install_mode="copy")
    transaction.transaction_id = transaction_id
    transaction.transaction_root = transaction_root
    transaction.backup_root = transaction_root / "backup"
    transaction._lock_nonce = str(owner.get("lock_nonce") or "")
    transaction._begun = True
    transaction._legacy_selected_provider_ids = []
    transaction._legacy_selection_is_default = False
    phase = str(record.get("phase") or "")
    if phase == "receipt-published":
        receipt_path = managed_root / ROLLBACK_RECEIPT
        receipt_operation = next(
            (row for row in operations if row.get("key") == "rollback-receipt"),
            None,
        )
        if (
            not isinstance(receipt_operation, dict)
            or not _path_matches_durable_identity(receipt_path, receipt_operation.get("desired") or {})
        ):
            raise ProviderError("committed retained restore receipt identity changed")
        contract_stage = Path(str(record.get("contract_stage_root") or ""))
        contract_identity = marker.get("retained_contract_stage_cleanup_identity")
        if _lexists(contract_stage):
            if not isinstance(contract_identity, dict):
                raise ProviderError("retained contract stage has no durable cleanup identity")
            _remove_tree_exact_manifest(contract_stage, contract_identity, "retained repository contract stage")
        cleanup = transaction._cleanup_success()
        receipt = _load_json(receipt_path, "committed retained restore receipt")
        receipt["transaction_cleanup"] = cleanup
        return {"status": "finalized-retained-restore", "receipt": receipt}
    if phase == "staging":
        # No external target has changed.  The partial private output has no
        # deletion authority, so preserve it, release the exact lock, and let
        # this invocation start a fresh canonical transaction.
        failure = transaction._abandon_retained_restore_staging(
            ProviderError("interrupted retained restore staging was preserved before retry")
        )
        return {"status": "abandoned-retained-staging", "receipt": failure}
    failure = transaction._rollback_retained_restore(
        ProviderError("interrupted retained restore reconciled before retry"),
        [dict(row) for row in operations],
    )
    if failure.get("status") != "current-restored":
        raise ProviderError(json.dumps(failure, ensure_ascii=False))
    return {"status": "restored-current"}


def _retained_restore_abandoned_directories(managed_root: Path) -> list[Path]:
    """List only canonical retained-restore diagnostics; never delete them."""

    preserved: list[Path] = []
    if not managed_root.is_dir() or _is_indirect(managed_root):
        return preserved
    for transaction_root in sorted(managed_root.glob(".transaction-*")):
        if (
            _is_indirect(transaction_root)
            or not transaction_root.is_dir()
            or not re.fullmatch(r"\.transaction-[0-9a-f]{12}", transaction_root.name)
        ):
            continue
        marker_path = transaction_root / TRANSACTION_MARKER
        secondary_path = transaction_root / TRANSACTION_JOURNAL_SECONDARY
        if not _lexists(marker_path) and not _lexists(secondary_path):
            continue
        try:
            marker = _load_json(marker_path, "retained restore diagnostic journal")
        except ProviderError:
            continue
        record = marker.get("retained_restore")
        transaction_id = str(marker.get("transaction_id") or "")
        if (
            marker.get("state") == "abandoned-private-staging"
            and marker.get("operation_kind") == "retained-generation-restore"
            and isinstance(record, dict)
            and record.get("phase") == "abandoned-precommit"
            and re.fullmatch(r"[0-9a-f]{32}", transaction_id)
            and transaction_root.name == f".transaction-{transaction_id[:12]}"
            and Path(os.path.abspath(str(marker.get("transaction_root") or "")))
            == Path(os.path.abspath(transaction_root))
        ):
            preserved.append(transaction_root)
    return preserved


def _abandoned_provider_verification_directories(managed_root: Path) -> list[Path]:
    """List only canonical, released Provider-verification diagnostics."""

    preserved: list[Path] = []
    if not managed_root.is_dir() or _is_indirect(managed_root):
        return preserved
    for transaction_root in sorted(managed_root.glob(".transaction-*")):
        if (
            _is_indirect(transaction_root)
            or not transaction_root.is_dir()
            or not re.fullmatch(r"\.transaction-[0-9a-f]{12}", transaction_root.name)
        ):
            continue
        marker_path = transaction_root / TRANSACTION_MARKER
        secondary_path = transaction_root / TRANSACTION_JOURNAL_SECONDARY
        if not _lexists(marker_path) and not _lexists(secondary_path):
            continue
        try:
            marker = _load_json(marker_path, "abandoned Provider verification journal")
            transaction_id = str(marker.get("transaction_id") or "")
            intent = marker.get("provider_verification_intent")
            immutable_owner = marker.get("immutable_owner")
            if (
                marker.get("state") != "abandoned-provider-verification"
                or _lexists(transaction_root / "post-commit-verification")
                or _lexists(_provider_cache.directory_deletion_quarantine_path(
                    transaction_root / "post-commit-verification",
                    hashlib.sha256(str(transaction_root / "post-commit-verification").encode("utf-8")).hexdigest(),
                ))
                or not isinstance(intent, dict)
                or intent.get("phase") != "abandoned-interrupted-output"
                or not isinstance(immutable_owner, dict)
                or immutable_owner.get("schema_version") != "wuyong-provider-install-owner/v1"
                or not re.fullmatch(r"[0-9a-f]{32}", transaction_id)
                or transaction_root.name != f".transaction-{transaction_id[:12]}"
                or Path(os.path.abspath(str(marker.get("transaction_root") or "")))
                != Path(os.path.abspath(transaction_root))
            ):
                continue
            _released_lock_owner(
                transaction_root / "released-install-lock",
                transaction_id=transaction_id,
                lock_nonce=str(marker.get("lock_nonce") or ""),
                transaction_root=transaction_root,
            )
            _validate_interrupted_provider_verification_output(
                transaction_root,
                marker,
            )
            _validate_abandoned_verification_failure_receipts(
                transaction_root,
                managed_root,
                marker,
            )
        except ProviderError:
            continue
        preserved.append(transaction_root)
    return preserved


def historical_rollback(args: argparse.Namespace) -> dict[str, Any]:
    """Restore the retained generation through the canonical transaction."""
    if not args.target_root:
        raise ProviderError("rollback requires an explicit --target-root")
    target_root = Path(os.path.abspath(Path(args.target_root).expanduser()))
    if not target_root.is_dir() or _is_indirect(target_root):
        raise ProviderError("rollback target root is missing, indirect or not a directory")
    resumed = _resume_retained_restore_without_contracts(target_root)
    if isinstance(resumed, dict) and resumed.get("status") == "finalized-retained-restore":
        return dict(resumed["receipt"])
    catalog, lock, compatibility, specs = load_contracts()
    skills = _parse_public_skills()
    _restore_interrupted_installation(
        target_root,
        catalog=catalog,
        lock=lock,
        compatibility=compatibility,
        specs=specs,
        skills=skills,
    )
    abandoned_verifications = _abandoned_provider_verification_directories(
        target_root / MANAGED_DIRECTORY,
    )
    if len(abandoned_verifications) >= MAX_ABANDONED_PROVIDER_VERIFICATIONS:
        raise ProviderError(
            "Provider verification diagnostic capacity is exhausted; "
            f"manual cleanup is required before another install "
            f"({len(abandoned_verifications)}/{MAX_ABANDONED_PROVIDER_VERIFICATIONS})"
        )
    _preflight_target(target_root)
    # A missing or mismatched retained generation is a read-only request
    # error, not a transaction.  Prove it before claiming the canonical lock;
    # restore_retained_generation repeats the proof after begin to close the
    # interval between this check and the durable transaction claim.
    active = _active_installation(target_root, skills)
    if active is None:
        raise ProviderError("rollback requires an active managed installation")
    previous = _load_previous_snapshot(
        target_root / MANAGED_DIRECTORY / PREVIOUS_INSTALL,
        target_root,
        str(active["installation_id"]),
        skills,
    )
    if tuple(row["id"] for row in previous["providers"]) != tuple(row["id"] for row in active["providers"]):
        raise ProviderError(
            "unsupported_provider_set_migration: historical rollback across Provider sets "
            "is unsupported; the current installation and retained snapshot are unchanged"
        )
    preserved_retained = _retained_restore_abandoned_directories(
        target_root / MANAGED_DIRECTORY
    )
    if len(preserved_retained) >= MAX_RETAINED_RESTORE_ABANDONED:
        raise ProviderError(
            "retained restore diagnostic limit reached; manual review is required before "
            f"another rollback ({len(preserved_retained)}/{MAX_RETAINED_RESTORE_ABANDONED})"
        )
    transaction = InstallTransaction(
        target_root,
        catalog,
        lock,
        compatibility,
        specs,
        skills,
        install_mode="copy",
        fail_at=args.fail_at if os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1" else "",
    )
    transaction._legacy_selected_provider_ids = []
    transaction._legacy_selection_is_default = False
    transaction.begin()
    try:
        return transaction.restore_retained_generation(fail_at=transaction.fail_at)
    except Exception as exc:
        marker_path = transaction.transaction_root / TRANSACTION_MARKER
        if _lexists(marker_path) and _lexists(transaction.managed_root / INSTALL_LOCK):
            marker = _load_json(marker_path, "failed retained restore journal")
            record = marker.get("retained_restore")
            if (
                marker.get("operation_kind") == "retained-generation-restore"
                and isinstance(record, dict)
                and record.get("phase") == "staging"
            ):
                failure = transaction._abandon_retained_restore_staging(exc)
                raise ProviderError(json.dumps(failure, ensure_ascii=False)) from exc
            failure = transaction.rollback(exc)
            raise ProviderError(json.dumps(failure, ensure_ascii=False)) from exc
        raise


def _candidate_contracts(
    candidate_root: Path,
    catalog: dict[str, Any],
    active_lock: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[ProviderSpec], dict[str, Any]]:
    if not candidate_root.is_dir() or _is_indirect(candidate_root):
        raise ProviderError(f"candidate root is missing, indirect or not a directory: {candidate_root}")
    _assert_plain_existing_ancestry(candidate_root, "Provider candidate root")
    paths = (
        (candidate_root / CANDIDATE_STATE, "Provider candidate state"),
        (candidate_root / CANDIDATE_LOCK, "Provider candidate Lock"),
        (candidate_root / CANDIDATE_COMPATIBILITY, "Provider candidate Compatibility Matrix"),
    )
    for path, label in paths:
        if not path.is_file() or _is_indirect(path):
            raise ProviderError(f"{label} is missing or indirect")
    state = _load_json(paths[0][0], paths[0][1])
    candidate_lock = _load_json(paths[1][0], paths[1][1])
    candidate_compatibility = _load_json(paths[2][0], paths[2][1])
    if (
        state.get("schema_version") != "wuyong-provider-candidate-state/v1"
        or state.get("candidate_root") != str(candidate_root.resolve(strict=True))
        or state.get("active_lock_digest_at_prepare") != _canonical_digest(active_lock)
        or state.get("candidate_catalog_digest") != _canonical_digest(catalog)
        or state.get("candidate_lock_digest") != _canonical_digest(candidate_lock)
        or state.get("candidate_compatibility_digest") != _canonical_digest(candidate_compatibility)
    ):
        raise ProviderError("candidate state identity or contract digest mismatch")
    specs = validate_contracts(catalog, candidate_lock, candidate_compatibility)
    return catalog, candidate_lock, candidate_compatibility, specs, state


def lifecycle_action(args: argparse.Namespace) -> dict[str, Any]:
    if args.action in {"activate", "rollback"} and args.target_root:
        lifecycle_target = Path(os.path.abspath(Path(args.target_root).expanduser()))
        if lifecycle_target.is_dir() and not _is_indirect(lifecycle_target):
            _resume_retained_restore_without_contracts(lifecycle_target)
    catalog, lock, _compatibility, specs = load_contracts()
    if args.action == "check-upstream":
        if args.offline:
            raise ProviderError("check-upstream requires network access and never changes the active lock")
        candidates: list[dict[str, Any]] = []
        for spec in specs:
            if spec.provider_id in {"graphify", "code-review-graph"}:
                package = spec.catalog.get("package_identity") or {}
                distribution = str(package.get("name") or "")
                url = f"https://pypi.org/pypi/{distribution}/json"
                with urllib.request.urlopen(
                    urllib.request.Request(url, headers={"User-Agent": "mouse-skill-provider-manager/1"}),
                    timeout=30,
                ) as response:
                    raw = response.read(4 * 1024 * 1024 + 1)
                if len(raw) > 4 * 1024 * 1024:
                    raise ProviderError(f"{spec.provider_id}: upstream metadata exceeds the response limit")
                latest = str(json.loads(raw.decode("utf-8"))["info"]["version"])
                identity = latest
            elif spec.provider_id == "codegraph":
                url = "https://registry.npmjs.org/@colbymchenry%2Fcodegraph"
                with urllib.request.urlopen(
                    urllib.request.Request(url, headers={"User-Agent": "mouse-skill-provider-manager/1"}),
                    timeout=30,
                ) as response:
                    raw = response.read(4 * 1024 * 1024 + 1)
                if len(raw) > 4 * 1024 * 1024:
                    raise ProviderError("codegraph: upstream metadata exceeds the response limit")
                latest = str(json.loads(raw.decode("utf-8"))["dist-tags"]["latest"])
                identity = latest
            elif spec.provider_id in {"xerj", "moli"}:
                repository = "xerj-org/xerj" if spec.provider_id == "xerj" else "lexmount/moli"
                url = f"https://api.github.com/repos/{repository}/releases/latest"
                with urllib.request.urlopen(
                    urllib.request.Request(url, headers={"User-Agent": "mouse-skill-provider-manager/1"}),
                    timeout=30,
                ) as response:
                    raw = response.read(4 * 1024 * 1024 + 1)
                if len(raw) > 4 * 1024 * 1024:
                    raise ProviderError(f"{spec.provider_id}: upstream metadata exceeds the response limit")
                latest = str(json.loads(raw.decode("utf-8"))["tag_name"])
                identity = latest.removeprefix("v")
            else:
                url = "https://api.github.com/repos/tt-a1i/archify/commits/main"
                with urllib.request.urlopen(
                    urllib.request.Request(url, headers={"User-Agent": "mouse-skill-provider-manager/1"}),
                    timeout=30,
                ) as response:
                    raw = response.read(4 * 1024 * 1024 + 1)
                if len(raw) > 4 * 1024 * 1024:
                    raise ProviderError("archify: upstream metadata exceeds the response limit")
                identity = str(json.loads(raw.decode("utf-8"))["sha"])
                latest = "main"
            active_identity = str(spec.lock.get("git_commit") or spec.version)
            candidates.append(
                {
                    "id": spec.provider_id,
                    "active_version": spec.version,
                    "active_source_identity": active_identity,
                    "upstream_candidate": latest,
                    "upstream_source_identity": identity,
                    "candidate_changed": identity not in {spec.version, active_identity},
                }
            )
        return {
            "status": "reported-only",
            "active_lock_unchanged": True,
            "providers": candidates,
            "network_requested": True,
        }
    if args.action == "rollback":
        return historical_rollback(args)
    candidate_root = Path(os.path.abspath(Path(args.candidate_root).expanduser())) if args.candidate_root else None
    if candidate_root is None:
        raise ProviderError(f"{args.action} requires --candidate-root")
    if args.action == "prepare-candidate":
        if not args.candidate_lock:
            raise ProviderError("prepare-candidate requires an explicit --candidate-lock")
        _assert_plain_existing_ancestry(candidate_root, "Provider candidate root")
        if _lexists(candidate_root) and (_is_indirect(candidate_root) or not candidate_root.is_dir()):
            raise ProviderError("candidate root is not a plain directory")
        candidate_root.mkdir(parents=True, exist_ok=True)
        if any(candidate_root.iterdir()):
            raise ProviderError("prepare-candidate requires an empty candidate root")
        candidate_lock_path = Path(os.path.abspath(Path(args.candidate_lock).expanduser()))
        if not candidate_lock_path.is_file() or _is_indirect(candidate_lock_path):
            raise ProviderError("candidate Lock is missing, indirect or not a regular file")
        candidate_lock = _load_json(candidate_lock_path, "explicit Provider candidate Lock")
        if args.candidate_compatibility:
            candidate_compatibility_path = Path(os.path.abspath(Path(args.candidate_compatibility).expanduser()))
            if not candidate_compatibility_path.is_file() or _is_indirect(candidate_compatibility_path):
                raise ProviderError("candidate Compatibility Matrix is missing, indirect or not a regular file")
            candidate_compatibility = _load_json(candidate_compatibility_path, "explicit Provider candidate Compatibility Matrix")
        else:
            candidate_compatibility = _compatibility
        candidate_specs = validate_contracts(catalog, candidate_lock, candidate_compatibility)
        (candidate_root / CANDIDATE_LOCK).write_text(
            json.dumps(candidate_lock, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        (candidate_root / CANDIDATE_COMPATIBILITY).write_text(
            json.dumps(candidate_compatibility, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        candidate_install_root = candidate_root / "managed-install"
        install_args = argparse.Namespace(
            scope="user", target_root=str(candidate_install_root), prepared_provider_root=args.prepared_provider_root,
            offline_cache=args.offline_cache, install_skills=False, install_mode="copy",
            skip_legacy_providers=True, format=args.format, fail_at="", offline=args.offline,
        )
        candidate_contract_bundle = (catalog, candidate_lock, candidate_compatibility, candidate_specs)
        receipt = install(install_args, contracts=candidate_contract_bundle)
        payload = {
            "schema_version": "wuyong-provider-candidate-state/v1",
            "candidate_root": str(candidate_root.resolve(strict=True)),
            "active_lock_digest_at_prepare": _canonical_digest(lock),
            "candidate_catalog_digest": _canonical_digest(catalog),
            "candidate_lock_digest": _canonical_digest(candidate_lock),
            "candidate_compatibility_digest": _canonical_digest(candidate_compatibility),
            "candidate_install_root": str(candidate_install_root.resolve(strict=True)),
            "candidate_installation_id": receipt.get("installation_id"),
            "prepared_at": _utc_now(),
            "status": "prepared",
        }
        (candidate_root / CANDIDATE_STATE).write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return payload
    candidate_catalog, candidate_lock, candidate_compatibility, candidate_specs, state = _candidate_contracts(
        candidate_root, catalog, lock
    )
    candidate_contract_bundle = (
        candidate_catalog,
        candidate_lock,
        candidate_compatibility,
        candidate_specs,
    )
    if args.action == "compatibility-test":
        candidate_install_root = Path(str(state.get("candidate_install_root") or ""))
        expected_candidate_root = candidate_root / "managed-install"
        if candidate_install_root.resolve(strict=True) != expected_candidate_root.resolve(strict=True):
            raise ProviderError("candidate install root identity mismatch")
        checked = check(
            argparse.Namespace(
                scope="user",
                target_root=str(candidate_install_root),
                install_skills=False,
                skip_legacy_providers=True,
                offline=False,
            ),
            doctor=True,
            contracts=candidate_contract_bundle,
        )
        if checked.get("status") != "pass":
            raise ProviderError("candidate Provider compatibility test failed")
        state.update({"status": "compatibility-pass", "tested_at": _utc_now()})
        (candidate_root / CANDIDATE_STATE).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        return state
    if args.action == "activate" and state.get("status") != "compatibility-pass":
        raise ProviderError("activate requires prepare-candidate and compatibility-test")
    if args.action == "activate":
        if not args.target_root:
            raise ProviderError("activate requires --target-root")
        if not args.install_skills:
            raise ProviderError("activate requires --install-skills so Provider and Skill rollback remain one combination")
        activation_root = Path(os.path.abspath(Path(args.target_root).expanduser()))
        candidate_resolved = candidate_root.resolve(strict=True)
        activation_resolved = activation_root.resolve(strict=False)
        try:
            activation_resolved.relative_to(candidate_resolved)
        except ValueError:
            pass
        else:
            raise ProviderError("activation target cannot be inside the candidate root")
        _preflight_target(activation_root)
        if _active_installation(activation_root, _parse_public_skills()) is None:
            raise ProviderError("activate requires an existing complete Provider-and-Skill combination for rollback")
        prepared = (
            Path(os.path.abspath(Path(args.prepared_provider_root).expanduser()))
            if args.prepared_provider_root
            else None
        )
        offline_cache = (
            Path(os.path.abspath(Path(args.offline_cache).expanduser()))
            if args.offline_cache
            else None
        )
        for input_root, label in ((prepared, "prepared Provider root"), (offline_cache, "offline cache root")):
            if input_root is not None:
                _assert_plain_existing_ancestry(input_root, label)
                if _is_indirect(input_root) or not input_root.is_dir():
                    raise ProviderError(f"{label} is missing, indirect or has the wrong type: {input_root}")
        node, cache_manifest = _preflight(
            candidate_specs,
            lock=candidate_lock,
            prepared_root=prepared,
            offline_cache=offline_cache,
        )
        path_budget = _preflight_windows_path_budget(
            activation_root,
            candidate_specs,
            prepared_root=prepared,
            cache_manifest=cache_manifest,
        )
        activation_skills = _parse_public_skills()
        transaction = InstallTransaction(
            activation_root,
            candidate_catalog,
            candidate_lock,
            candidate_compatibility,
            candidate_specs,
            activation_skills,
            install_mode=args.install_mode,
            fail_at=args.fail_at if os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1" else "",
        )
        transaction._legacy_selected_provider_ids = (
            [] if bool(args.skip_legacy_providers) else list(_legacy_adapters.DEFAULT_PROVIDER_IDS)
        )
        transaction._legacy_selection_is_default = not bool(args.skip_legacy_providers)
        transaction.begin()
        try:
            transaction.activate_repository_contracts(candidate_lock, candidate_compatibility)
            activated = _execute_install_transaction(
                transaction,
                args,
                prepared=prepared,
                offline_cache=offline_cache,
                node=node,
                path_budget=path_budget,
            )
        except Exception:
            raise
        state.update({
            "status": "activated",
            "activated_at": _utc_now(),
            "activated_installation_id": activated.get("installation_id"),
            "activated_target_root": str(activation_root.resolve(strict=True)),
        })
        (candidate_root / CANDIDATE_STATE).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        return {
            **state,
            "active_lock_scope": "repository-and-managed-install-root",
            "repository_lock_modified": True,
            "previous_generation_retained": activated.get("previous_installation_snapshot"),
            "installation": activated,
        }

    raise ProviderError(f"unsupported Provider lifecycle action: {args.action}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog="rollback requires --target-root and restores only the single identity-bound previous Provider-and-Skill generation",
    )
    parser.add_argument("action", nargs="?", choices=("install", "check", "dry-run", "doctor", "validate", "check-upstream", "prepare-candidate", "compatibility-test", "activate", "rollback", "cache-status", "cache-verify", "cache-prepare", "cache-prune"))
    parser.add_argument("--mode", choices=("ensure", "check", "plan"))
    parser.add_argument(
        "--scope",
        choices=("user", "codex-home", "claude-home", "gemini-home", "repo"),
        default="user",
        help="Skill installation root scope: user, codex-home, claude-home, gemini-home, or repo.",
    )
    parser.add_argument("--target-root")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--offline-cache")
    parser.add_argument("--cache-root")
    parser.add_argument("--import-cache")
    parser.add_argument("--active-install-root", action="append", default=[])
    parser.add_argument("--prepared-provider-root")
    parser.add_argument("--install-skills", action="store_true")
    parser.add_argument("--install-mode", choices=("copy", "link"), default="link")
    parser.add_argument("--skip-legacy-providers", action="store_true")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    parser.add_argument("--fail-at", default="")
    parser.add_argument("--candidate-root")
    parser.add_argument("--candidate-lock")
    parser.add_argument("--candidate-compatibility")
    return parser


def _effective_action(args: argparse.Namespace) -> str:
    if args.action:
        return args.action
    return {"ensure": "install", "check": "check", "plan": "dry-run"}.get(args.mode or "ensure", "install")


def _format_text(report: dict[str, Any]) -> str:
    # Platform installers use text mode and Windows consoles are commonly
    # configured with a legacy encoding.  Escaping non-ASCII preserves the
    # complete ProviderError instead of letting console encoding mask it.
    return json.dumps(report, ensure_ascii=True, indent=2)


def _diagram_design_resources(args: argparse.Namespace, action: str) -> dict[str, Any] | None:
    """Install the immutable design resources independently of executable Providers.

    A completed resource installation is reusable if the Provider transaction
    later fails. It never participates in Provider generation rollback.
    """
    if not args.install_skills or action not in {"install", "check", "doctor", "dry-run"}:
        return None
    target = _resolve_target_root(args.scope, args.target_root)
    if target is None:
        return None
    script = Path(__file__).resolve().parents[1] / "wuyong-task-wizard/internal-modules/wuyong-diagram-designer/scripts/diagram_design_resources.py"
    spec = importlib.util.spec_from_file_location("_diagram_design_resources", script)
    if spec is None or spec.loader is None:
        raise ProviderError("diagram-design resource installer is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    lock_path = script.parent.parent / "templates/diagram-design-lock.json"
    archive = None
    if args.offline:
        commit = json.loads(lock_path.read_text(encoding="utf-8"))["git_commit"]
        archive = Path(args.offline_cache) / f"diagram-design-{commit}.zip"
    try:
        return module.install_resources(
            target, mode={"install": "ensure", "dry-run": "plan"}.get(action, "check"),
            archive=archive, lock_path=lock_path,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        raise ProviderError(f"diagram-design resources unavailable: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    action = _effective_action(args)
    if args.offline and not args.offline_cache:
        parser.error("--offline requires --offline-cache")
    try:
        design_resources = _diagram_design_resources(args, action)
        if action.startswith("cache-"):
            _catalog, lock, _compatibility, _specs = load_contracts()
            raw_cache = args.cache_root or args.offline_cache
            if not raw_cache:
                raise ProviderError(f"{action} requires --cache-root")
            cache_root = Path(os.path.abspath(Path(raw_cache).expanduser()))
            try:
                if action == "cache-prepare":
                    if not args.import_cache:
                        raise ProviderError("cache-prepare requires --import-cache")
                    report = _provider_cache.prepare_from_flat(
                        cache_root,
                        Path(os.path.abspath(Path(args.import_cache).expanduser())),
                        lock,
                    )
                elif action == "cache-status":
                    report = _provider_cache.status(cache_root, lock)
                elif action == "cache-verify":
                    verified = _provider_cache.load_and_verify(cache_root, lock)
                    report = {
                        "status": "valid",
                        "cache_root": verified["cache_root"],
                        "lock_digest": verified["lock_digest"],
                        "objects": verified["object_count"],
                        "verified_bytes": verified["verified_bytes"],
                    }
                else:
                    active_roots = [Path(os.path.abspath(Path(item).expanduser())) for item in args.active_install_root]
                    if args.target_root:
                        active_roots.append(Path(os.path.abspath(Path(args.target_root).expanduser())))
                    report = _provider_cache.prune(cache_root, lock, active_roots)
            except PermissionError as exc:
                raise _CacheOperationUnavailable(
                    action,
                    "cache-operation-lease",
                    str(exc),
                ) from exc
            except _provider_cache.CacheError as exc:
                raise ProviderError(str(exc)) from exc
        elif action == "install":
            report = install(args)
        elif action == "dry-run":
            report = plan(args)
        elif action == "check":
            report = check(args, doctor=False)
        elif action == "doctor":
            report = check(args, doctor=True)
        elif action == "validate":
            catalog, lock, compatibility, specs = load_contracts()
            report = {
                "status": "pass",
                "provider_ids": [spec.provider_id for spec in specs],
                "catalog_digest": _canonical_digest(catalog),
                "lock_digest": _canonical_digest(lock),
                "compatibility_digest": _canonical_digest(compatibility),
            }
        else:
            report = lifecycle_action(argparse.Namespace(**{**vars(args), "action": action}))
        if design_resources is not None:
            report["diagram_design_resources"] = design_resources
    except _CacheOperationUnavailable as exc:
        report = {
            "status": "unavailable",
            "operation": exc.operation,
            "phase": exc.phase,
            "reason": exc.reason,
        }
        print(json.dumps(report, ensure_ascii=True, indent=2) if args.format == "json" else _format_text(report))
        return 1
    except ProviderError as exc:
        report = {"status": "blocked", "error": str(exc)}
        print(json.dumps(report, ensure_ascii=True, indent=2) if args.format == "json" else _format_text(report))
        return 1
    print(json.dumps(report, ensure_ascii=True, indent=2) if args.format == "json" else _format_text(report))
    return 0 if report.get("status") not in {"blocked", "partial", "unavailable", "rollback-incomplete"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
