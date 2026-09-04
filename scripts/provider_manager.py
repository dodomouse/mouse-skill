#!/usr/bin/env python3
"""Canonical transaction manager for mouse-skill external providers and Skills.

Catalog and lock files are descriptive data.  Every download, install and
process argv is constructed by the provider-specific code in this module.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import importlib.util
import json
import os
import platform
import re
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


ROOT = Path(__file__).resolve().parents[1]
CATALOG_PATH = ROOT / "external-projects" / "provider-catalog.json"
LOCK_PATH = ROOT / "external-projects" / "provider-lock.json"
COMPATIBILITY_PATH = ROOT / "external-projects" / "compatibility-matrix.json"
VERSION_REGISTRY = ROOT / "wuyong-skill-versions.md"
LEGACY_BOOTSTRAP = ROOT / "scripts" / "external_dependency_bootstrap.py"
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

PROVIDER_IDS = ("graphify", "code-review-graph", "codegraph", "archify")
PROVIDER_GROUP = "code-intelligence"
MANAGED_DIRECTORY = ".wuyong-third-party"
RUNTIME_MANIFEST = "provider-runtime.json"
INSTALL_RECEIPT = "provider-install-receipt.json"
PREVIOUS_INSTALL = "previous-install"
SNAPSHOT_MANIFEST = "snapshot.json"
ROLLBACK_RECEIPT = "provider-rollback-receipt.json"
CANDIDATE_STATE = "candidate-state.json"
CANDIDATE_LOCK = "candidate-lock.json"
CANDIDATE_COMPATIBILITY = "candidate-compatibility.json"
CONTRACT_ACTIVATION_LOCK = ".provider-contract-activation.lock"
TRANSACTION_MARKER = ".wuyong-provider-transaction.json"
INSTALL_LOCK = ".provider-install.lock"
MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_FILES = 50_000
MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 180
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
}
KNOWN_PLATFORMS = {"windows", "linux", "macos"}
KNOWN_ARCHITECTURES = {"x86_64", "arm64"}


class ProviderError(RuntimeError):
    pass


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str
    truncated: bool
    timed_out: bool
    background_processes_started: bool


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


@dataclass
class StagedProvider:
    spec: ProviderSpec
    payload_root: Path
    executable: Path
    interpreter: Path | None
    receipt: dict[str, Any]


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _canonical_digest(value: Any) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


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
        size = path.stat().st_size
        total += size
        rows.append({"path": path.relative_to(root).as_posix(), "bytes": size, "sha256": _file_sha256(path)})
        if len(rows) > MAX_ARCHIVE_FILES or total > MAX_ARCHIVE_BYTES:
            raise ProviderError("managed Provider payload exceeds file-count or total-size limits")
    return {"file_count": len(rows), "total_bytes": total, "manifest_digest": _canonical_digest(rows)}


def _load_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ProviderError(f"cannot read {label}: {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ProviderError(f"{label} must be a JSON object: {path}")
    return value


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
    expected_root = str(target_root.resolve(strict=True))
    owned: list[Path] = []
    for candidate in managed_root.glob(f"{prefix}-*.json"):
        if candidate.parent != managed_root or _is_indirect(candidate):
            continue
        try:
            mode = candidate.stat(follow_symlinks=False).st_mode
        except OSError:
            continue
        if not stat.S_ISREG(mode):
            continue
        try:
            payload = _load_json(candidate, "Provider failure receipt")
        except ProviderError:
            continue
        identifier = str(payload.get(identifier_field) or "")
        if (
            payload.get("schema_version") != schema_version
            or payload.get("target_root") != expected_root
            or not identifier
            or candidate.name != f"{prefix}-{identifier}.json"
        ):
            continue
        owned.append(candidate)
    owned.sort(key=lambda path: path.stat(follow_symlinks=False).st_mtime_ns)
    for obsolete in owned[:-keep]:
        obsolete.unlink()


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


def validate_contracts(
    catalog: dict[str, Any], lock: dict[str, Any], compatibility: dict[str, Any]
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
        for provider_id in PROVIDER_IDS
        if provider_id not in catalog_rows
        or provider_id not in lock_rows
        or provider_id not in compatibility_rows
    ]
    if missing:
        raise ProviderError("required providers missing from Catalog/Lock/Compatibility Matrix: " + ", ".join(missing))
    specs: list[ProviderSpec] = []
    for provider_id in PROVIDER_IDS:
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
    argv: Iterable[os.PathLike[str] | str], *, cwd: Path, timeout: int = DEFAULT_TIMEOUT_SECONDS, env: dict[str, str] | None = None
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
            if os.name == "nt":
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
            if any(thread.is_alive() for thread in threads):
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
    return CommandResult(
        returncode,
        bytes(buffers["stdout"]).decode("utf-8", errors="replace"),
        bytes(buffers["stderr"]).decode("utf-8", errors="replace"),
        truncated,
        timed_out,
        background_processes_started,
    )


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
    return [uv, "--cache-dir", cache, *arguments]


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
    configured = os.environ.get("CODEX_HOME")
    if configured:
        return Path(os.path.abspath(Path(configured).expanduser() / "skills"))
    home = os.environ.get("USERPROFILE") or os.environ.get("HOME")
    if not home:
        raise ProviderError("CODEX_HOME or a user home directory is required")
    return Path(os.path.abspath(Path(home) / ".codex" / "skills"))


def _artifact_from_cache(spec: ProviderSpec, cache: Path) -> Path:
    explicit = str(spec.lock.get("cache_filename") or "")
    artifact_filename = str(spec.lock.get("artifact_filename") or "")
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


def _obtain_artifact(spec: ProviderSpec, download_root: Path, offline_cache: Path | None) -> Path:
    if offline_cache is not None:
        artifact = _artifact_from_cache(spec, offline_cache)
    else:
        identity = str(spec.lock.get("artifact_url_or_registry_identity") or "")
        if not identity.startswith("https://"):
            raise ProviderError(f"{spec.provider_id}: active lock has no fixed HTTPS artifact URL")
        locked_filename = str(spec.lock.get("artifact_filename") or "")
        if not locked_filename or Path(locked_filename).name != locked_filename:
            raise ProviderError(f"{spec.provider_id}: active lock requires a portable artifact_filename")
        artifact = download_root / locked_filename
        _download_bounded(identity, artifact)
    expected = str(spec.lock.get("artifact_sha256_or_registry_integrity") or "")
    locked_size = spec.lock.get("artifact_size_bytes")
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
        _create_copy_venv(environment_root, cwd=work_root)
        environment_python = environment_root / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        install_deps: list[Path | str] = _uv_command(
            uv,
            install_paths["uv_cache"],
            "pip",
            "install",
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
        if not (package_root / "package.json").is_file() and (package_root / "archify" / "package.json").is_file():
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
    work_root = stage_root / spec.provider_id
    work_root.mkdir(parents=True, exist_ok=False)
    payload = work_root / "payload"
    if prepared_root is not None:
        executable, interpreter, detail = _prepared_provider(spec, prepared_root, payload)
    else:
        artifact = _obtain_artifact(spec, work_root, offline_cache)
        executable, interpreter, detail = _archive_provider(spec, artifact, work_root, payload, node, offline_cache)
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
    (work_root / "provisional-receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return StagedProvider(spec, payload, executable, interpreter, receipt)


def _provider_argv(staged: StagedProvider, action: str) -> list[str]:
    prefix = [str(staged.interpreter), str(staged.executable)] if staged.interpreter else [str(staged.executable)]
    fixture = staged.payload_root / "provider-package.json"
    if fixture.is_file():
        return [*prefix, action, staged.spec.provider_id]
    if staged.spec.provider_id in {"graphify", "code-review-graph", "codegraph"}:
        return [*prefix, "--version"] if action == "version" else [*prefix, "--help"]
    # Archify 2.15.0 has no public --version flag.  Its exact version is
    # already verified from the locked package.json during staging; both
    # executable handshakes therefore use the public doctor command.
    return [*prefix, "doctor", "--json"]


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


def _run_verification_command(
    staged: StagedProvider,
    *,
    action: str,
    argv: list[str],
    cwd: Path,
    environment: dict[str, str],
    results: list[dict[str, Any]],
    prepared_fixture: bool,
) -> CommandResult:
    result = _run_bounded(argv, cwd=cwd, env=environment)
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
        raise ProviderError(
            f"{staged.spec.provider_id}: {action} verification failed: "
            f"exit_code={result.returncode}; timed_out={result.timed_out}; "
            f"truncated={result.truncated}; "
            f"background_processes_started={result.background_processes_started}; "
            f"stderr={stderr!r}; stdout={stdout!r}"
        )
    if prepared_fixture:
        try:
            observed = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise ProviderError(f"{staged.spec.provider_id}: fixture verification output is malformed") from exc
        if observed != {"provider": staged.spec.provider_id, "action": action, "status": "ok"}:
            raise ProviderError(f"{staged.spec.provider_id}: fixture verification identity mismatch")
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
        )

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
) -> dict[str, Any]:
    if fail_at == f"verify:{staged.spec.provider_id}":
        raise ProviderError(f"injected provider verification failure: {staged.spec.provider_id}")
    results: list[dict[str, Any]] = []
    environment = dict(os.environ)
    verification_root = state_root or (staged.payload_root.parent / "verification-state")
    verification_root.mkdir(parents=True, exist_ok=True)
    provider_home = verification_root / "provider-home"
    provider_temp = verification_root / "provider-temp"
    provider_home.mkdir(exist_ok=True)
    provider_temp.mkdir(exist_ok=True)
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
    })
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
        )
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
    if capability_fixture and provisional_receipt.is_file() and not _is_indirect(provisional_receipt):
        provisional_receipt.write_text(
            json.dumps(staged.receipt, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return staged.receipt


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
    }
    (target / ".aiskill-managed.json").write_text(json.dumps(marker, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")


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
    receipt = _load_json(receipt_path, "active Provider install receipt")
    installation_id = str(runtime.get("installation_id") or "")
    if (
        runtime.get("schema_version") != "wuyong-provider-runtime/v1"
        or receipt.get("schema_version") != "wuyong-provider-install-receipt/v1"
        or receipt.get("status") != "success"
        or not installation_id
        or receipt.get("installation_id") != installation_id
    ):
        raise ProviderError("existing managed runtime and install receipt are not identity-bound")
    rows = runtime.get("providers")
    if not isinstance(rows, list) or {str(row.get("id")) for row in rows if isinstance(row, dict)} != set(PROVIDER_IDS):
        raise ProviderError("existing managed runtime does not contain the required Provider group")
    providers: list[dict[str, Any]] = []
    resolver = _load_provider_resolver()
    for provider_id in PROVIDER_IDS:
        matches = [row for row in rows if isinstance(row, dict) and row.get("id") == provider_id]
        if len(matches) != 1:
            raise ProviderError(f"existing Provider runtime identity is ambiguous: {provider_id}")
        source = Path(str(matches[0].get("runtime_root") or ""))
        if not source.is_dir() or _is_indirect(source):
            raise ProviderError(f"existing Provider payload is missing or indirect: {provider_id}")
        relative = _relative_target(source, target_root, f"existing Provider {provider_id}")
        relative_parts = Path(relative).parts
        canonical = (
            relative_parts == (MANAGED_DIRECTORY, "archify")
            if provider_id == "archify"
            else len(relative_parts) == 4
            and relative_parts[:3] == (MANAGED_DIRECTORY, "providers", provider_id)
        )
        if not canonical:
            raise ProviderError(f"existing Provider runtime root is outside its canonical layout: {provider_id}")
        try:
            resolved_provider = resolver.resolve_provider(target_root, provider_id)
        except Exception as exc:
            raise ProviderError(f"existing Provider runtime identity is invalid: {provider_id}: {exc}") from exc
        if Path(str(resolved_provider.get("runtime_root") or "")).resolve(strict=True) != source.resolve(strict=True):
            raise ProviderError(f"existing Provider resolver target mismatch: {provider_id}")
        providers.append({"id": provider_id, "source": source, "target_relative": relative})
    expected_skills = {row["name"]: row for row in skills}
    receipt_skills = receipt.get("skills")
    if len(expected_skills) != 8 or not isinstance(receipt_skills, list) or {
        str(row.get("name")) for row in receipt_skills if isinstance(row, dict)
    } != set(expected_skills):
        raise ProviderError("existing install receipt does not bind exactly eight public Skills")
    skill_rows: list[dict[str, Any]] = []
    for name in sorted(expected_skills):
        source = target_root / name
        if source.is_symlink():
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
            if marker_payload.get("repository") != "dodomouse/aiskill" or marker_payload.get("skill_name") != name:
                raise ProviderError(f"existing copied Skill marker identity mismatch: {name}")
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
        })
    skill_rows: list[dict[str, Any]] = []
    for row in active["skills"]:
        recorded = {key: row[key] for key in ("name", "target_relative", "kind")}
        if row["kind"] == "directory":
            copied = payload / "skills" / row["name"]
            _safe_copy_tree(row["source"], copied)
            recorded.update({"snapshot_relative": copied.relative_to(destination).as_posix(), "identity": _tree_identity(copied)})
        else:
            recorded["link_source"] = row["link_source"]
        skill_rows.append(recorded)
    manifest = {
        "schema_version": "wuyong-provider-install-snapshot/v1",
        "snapshot_id": uuid.uuid4().hex,
        "target_root": str(target_root.resolve(strict=True)),
        "active_installation_id": active_installation_id,
        "previous_installation_id": active["installation_id"],
        "runtime_sha256": _file_sha256(payload / RUNTIME_MANIFEST),
        "receipt_sha256": _file_sha256(payload / INSTALL_RECEIPT),
        "metadata_identity": _tree_identity(metadata_target),
        "repository_lock_sha256": _file_sha256(repository_lock_target),
        "repository_compatibility_sha256": _file_sha256(repository_compatibility_target),
        "providers": provider_rows,
        "skills": skill_rows,
        "captured_at": _utc_now(),
    }
    (destination / SNAPSHOT_MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def _load_previous_snapshot(snapshot_root: Path, target_root: Path, active_installation_id: str, skills: list[dict[str, str]]) -> dict[str, Any]:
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
    payload = snapshot_root / "payload"
    runtime_path = payload / RUNTIME_MANIFEST
    receipt_path = payload / INSTALL_RECEIPT
    metadata_root = payload / "metadata"
    for path, label in (
        (runtime_path, "snapshot runtime manifest"),
        (receipt_path, "snapshot install receipt"),
        (metadata_root, "snapshot identity metadata"),
    ):
        _assert_plain_ancestry(path, snapshot_root.resolve(strict=True), label)
    if (
        not runtime_path.is_file()
        or _is_indirect(runtime_path)
        or _file_sha256(runtime_path) != manifest.get("runtime_sha256")
        or not receipt_path.is_file()
        or _is_indirect(receipt_path)
        or _file_sha256(receipt_path) != manifest.get("receipt_sha256")
        or not metadata_root.is_dir()
        or _tree_identity(metadata_root) != manifest.get("metadata_identity")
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
    validate_contracts(previous_catalog, previous_lock, previous_compatibility)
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
    if not isinstance(providers, list) or {str(row.get("id")) for row in providers if isinstance(row, dict)} != set(PROVIDER_IDS):
        raise ProviderError("previous installation snapshot Provider inventory mismatch")
    runtime_rows = {
        str(row.get("id")): row
        for row in previous_runtime.get("providers", [])
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    if set(runtime_rows) != set(PROVIDER_IDS):
        raise ProviderError("previous installation snapshot runtime Provider inventory mismatch")
    for row in providers:
        provider_id = str(row.get("id") or "")
        target_relative = str(row.get("target_relative") or "")
        target = _snapshot_target(target_root, target_relative, "snapshot Provider target")
        target_parts = Path(target_relative).parts
        canonical_target = (
            target_parts == (MANAGED_DIRECTORY, "archify")
            if provider_id == "archify"
            else len(target_parts) == 4
            and target_parts[:3] == (MANAGED_DIRECTORY, "providers", provider_id)
        )
        if not canonical_target:
            raise ProviderError(f"previous installation snapshot Provider target is outside its canonical layout: {provider_id}")
        runtime_target = Path(str(runtime_rows[provider_id].get("runtime_root") or ""))
        if Path(os.path.abspath(runtime_target)) != target:
            raise ProviderError(f"previous installation snapshot Provider target mismatch: {provider_id}")
        source = _snapshot_target(snapshot_root, str(row.get("snapshot_relative") or ""), "snapshot Provider payload")
        _assert_plain_ancestry(source, snapshot_root.resolve(strict=True), "snapshot Provider payload")
        if not source.is_dir() or _tree_identity(source) != row.get("identity"):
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
            if not source.is_dir() or _tree_identity(source) != row.get("identity"):
                raise ProviderError(f"previous installation snapshot Skill integrity mismatch: {name}")
            row["source"] = str(source)
        elif row.get("kind") == "repository-symlink":
            expected = (ROOT / next(item["path"] for item in skills if item["name"] == name)).resolve(strict=True)
            if row.get("link_source") != str(expected):
                raise ProviderError(f"previous installation snapshot Skill link identity mismatch: {name}")
        else:
            raise ProviderError(f"previous installation snapshot Skill kind is unsupported: {name}")
    manifest["runtime_source"] = str(runtime_path)
    manifest["receipt_source"] = str(receipt_path)
    manifest["metadata_source"] = str(metadata_root)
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
        resolved = resolver.resolve_provider(target_root, provider_id)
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
    if runtime_path.is_file() and resolution != "managed":
        raise ProviderError(f"existing Provider target is not active-managed: {provider_id}")
    if not runtime_path.is_file() and (provider_id != "archify" or resolution != "legacy-managed"):
        raise ProviderError("only identity-validated legacy Archify can migrate without an active runtime")


class InstallTransaction:
    def __init__(
        self,
        target_root: Path,
        catalog: dict[str, Any],
        lock: dict[str, Any],
        compatibility: dict[str, Any],
        specs: list[ProviderSpec],
        skills: list[dict[str, str]],
        *,
        install_mode: str,
        fail_at: str,
        snapshot_repository_contracts: tuple[Path, Path] | None = None,
    ) -> None:
        self.target_root = target_root
        self.managed_root = target_root / MANAGED_DIRECTORY
        self.catalog = catalog
        self.lock = lock
        self.compatibility = compatibility
        self.specs = specs
        self.skills = skills
        self.install_mode = install_mode
        self.fail_at = fail_at
        self.snapshot_repository_contracts = snapshot_repository_contracts
        self.transaction_id = uuid.uuid4().hex
        self.transaction_root = self.managed_root / f".transaction-{self.transaction_id}"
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

    def begin(self) -> None:
        if _lexists(self.managed_root) and _is_indirect(self.managed_root):
            raise ProviderError(f"managed Provider root is indirect: {self.managed_root}")
        if _lexists(self.managed_root / INSTALL_LOCK):
            raise ProviderError(f"another Provider installation transaction is active: {self.managed_root / INSTALL_LOCK}")
        self.target_root.mkdir(parents=True, exist_ok=True)
        self.managed_root.mkdir(parents=True, exist_ok=True)
        _assert_plain_ancestry(self.managed_root, self.target_root.resolve(strict=False), "managed Provider root")
        (self.managed_root / INSTALL_LOCK).mkdir()
        self.transaction_root.mkdir()
        marker = {
            "schema_version": "wuyong-provider-install-transaction/v1",
            "transaction_id": self.transaction_id,
            "target_root": str(self.target_root),
            "created_at": _utc_now(),
        }
        (self.transaction_root / TRANSACTION_MARKER).write_text(json.dumps(marker, sort_keys=True) + "\n", encoding="utf-8")

    def stage_providers(self, prepared_root: Path | None, offline_cache: Path | None, node: Path) -> None:
        stage_root = self.transaction_root / "provider-stage"
        stage_root.mkdir()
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
            if _lexists(stable):
                raise ProviderError("orphaned previous installation snapshot has no active installation")
            return
        if _lexists(stable):
            _load_previous_snapshot(stable, self.target_root, manifest["previous_installation_id"], self.skills)

    def _promote_previous_snapshot(self) -> bool:
        if not self.previous_snapshot_candidate.is_dir():
            return False
        stable = self.managed_root / PREVIOUS_INSTALL
        self.old_previous_snapshot_present = self._backup(
            stable,
            Path("previous-install-generation"),
        )
        _atomic_replace(self.previous_snapshot_candidate, stable)
        self.previous_snapshot_promoted = True
        return True

    def verify_providers(self) -> None:
        if [item.spec.provider_id for item in self.staged] != [item.provider_id for item in self.specs]:
            raise ProviderError("Provider verification requires the complete staged Provider group")
        for staged in self.staged:
            _verify_provider(staged, fail_at=self.fail_at)

    def _backup(self, target: Path, relative: Path, *, allow_indirect: bool = False) -> bool:
        if not _lexists(target):
            return False
        if _is_indirect(target) and not allow_indirect:
            raise ProviderError(f"refusing to replace an indirect managed target: {target}")
        backup = self.backup_root / relative
        backup.parent.mkdir(parents=True, exist_ok=True)
        os.replace(target, backup)
        return True

    def commit_providers(self) -> dict[str, Any]:
        self.backup_root.mkdir()
        self.committed_providers = True
        # Prove every collision belongs to the still-active runtime before its
        # manifest is moved into the transaction backup.  Keep a tree identity
        # and re-check immediately before each payload is replaced so the
        # manifest move cannot turn ownership checking into a PATH fallback or
        # leave a replacement race unobserved.
        replaceable_identities: dict[str, dict[str, Any] | None] = {}
        for staged in self.staged:
            target = (
                self.managed_root / "archify"
                if staged.spec.provider_id == "archify"
                else self.managed_root / "providers" / staged.spec.provider_id / staged.spec.lock_id
            )
            _assert_replaceable_provider_target(self.target_root, staged.spec.provider_id, target)
            replaceable_identities[staged.spec.provider_id] = _tree_identity(target) if _lexists(target) else None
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
        os.replace(metadata_stage, metadata_root)
        runtime_rows: list[dict[str, Any]] = []
        catalog_digest = _canonical_digest(self.catalog)
        lock_digest = _canonical_digest(self.lock)
        compatibility_digest = _canonical_digest(self.compatibility)
        final_interpreters: dict[str, Path | None] = {}
        for staged in self.staged:
            if staged.spec.provider_id == "archify":
                target = self.managed_root / "archify"
                relative_backup = Path("providers") / "archify"
            else:
                target = self.managed_root / "providers" / staged.spec.provider_id / staged.spec.lock_id
                relative_backup = Path("providers") / staged.spec.provider_id / staged.spec.lock_id
            target.parent.mkdir(parents=True, exist_ok=True)
            expected_identity = replaceable_identities[staged.spec.provider_id]
            if (_tree_identity(target) if _lexists(target) else None) != expected_identity:
                raise ProviderError(f"existing Provider target changed after ownership validation: {staged.spec.provider_id}")
            self._backup(target, relative_backup)
            self.provider_targets[staged.spec.provider_id] = target
            _atomic_replace(staged.payload_root, target)
            executable = target / staged.executable.relative_to(staged.payload_root)
            interpreter = staged.interpreter
            if interpreter is not None:
                try:
                    interpreter = target / interpreter.relative_to(staged.payload_root)
                except ValueError:
                    # Node and an explicitly selected host interpreter remain
                    # absolute host prerequisites.  Environment interpreters
                    # inside the staged payload must follow the atomic move.
                    interpreter = interpreter.resolve(strict=True)
            interpreter_sha256 = _file_sha256(interpreter) if interpreter and interpreter.is_file() else ""
            final_interpreters[staged.spec.provider_id] = interpreter
            provider_source_revision = (
                staged.spec.lock.get("git_commit")
                or staged.spec.lock.get("artifact_sha256_or_registry_integrity")
            )
            staged_detail = staged.receipt.get("detail") if isinstance(staged.receipt.get("detail"), dict) else {}
            library_relative = str(staged_detail.get("library_entry") or "")
            library_entry = target / library_relative if library_relative else None
            library_entry_sha256 = _file_sha256(library_entry) if library_entry and library_entry.is_file() else ""
            if library_relative and library_entry_sha256 != staged_detail.get("library_entry_sha256"):
                raise ProviderError(f"{staged.spec.provider_id}: managed library entry identity changed during commit")
            library_interpreter_relative = str(staged_detail.get("library_interpreter") or "")
            library_interpreter = target / library_interpreter_relative if library_interpreter_relative else None
            library_interpreter_sha256 = (
                _file_sha256(library_interpreter)
                if library_interpreter and library_interpreter.is_file()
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
                identity_path = _assert_within(target / relative_value, target, f"{identity_name} identity")
                identity_digest = _file_sha256(identity_path) if identity_path.is_file() and not _is_indirect(identity_path) else ""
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
                "executable_sha256": _file_sha256(executable),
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
            provider_receipt = target / ".wuyong-provider-receipt.json"
            provider_receipt.write_text(json.dumps(installed_receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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
        runtime_path.write_text(json.dumps(runtime, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for staged in self.staged:
            target = self.provider_targets[staged.spec.provider_id]
            installed = StagedProvider(
                staged.spec,
                target,
                target / staged.executable.relative_to(staged.payload_root),
                final_interpreters[staged.spec.provider_id],
                staged.receipt,
            )
            _verify_provider(
                installed,
                fail_at=self.fail_at,
                capability_fixture=False,
                state_root=self.transaction_root / "post-commit-verification" / staged.spec.provider_id,
            )
        return runtime

    def stage_skills(self) -> dict[str, str]:
        stage_root = self.transaction_root / "skill-stage"
        stage_root.mkdir()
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
        (stage_root / ".migration-plan.json").write_text(
            json.dumps({"schema_version": "wuyong-visible-skill-migration-plan/v1", "remove": migration_plan}, indent=2) + "\n",
            encoding="utf-8",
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
            _atomic_replace(stage_root / name, target)

    def cross_verify(self) -> dict[str, Any]:
        if self.fail_at == "cross":
            raise ProviderError("injected cross verification failure")
        runtime = _load_json(self.managed_root / RUNTIME_MANIFEST, "installed Provider runtime")
        rows = runtime.get("providers")
        if not isinstance(rows, list) or {str(row.get("id")) for row in rows if isinstance(row, dict)} != set(PROVIDER_IDS):
            raise ProviderError("installed Provider runtime does not contain exactly the required Provider group")
        for row in rows:
            runtime_root = Path(str(row.get("runtime_root") or ""))
            executable = Path(str(row.get("executable") or ""))
            receipt = Path(str(row.get("install_receipt") or ""))
            _assert_within(runtime_root, self.managed_root, "Provider runtime")
            if not runtime_root.is_dir() or not executable.is_file() or not receipt.is_file():
                raise ProviderError(f"installed Provider runtime is incomplete: {row.get('id')}")
        installed_names = {row["name"] for row in self.skills}
        if len(installed_names) != 8 or "wuyong-code-review" not in installed_names:
            raise ProviderError(f"public Skill set must contain 8 entries including wuyong-code-review: {sorted(installed_names)}")
        forbidden = {"wuyong-graphify", "wuyong-codegraph", "wuyong-code-review-graph", "wuyong-archify"}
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
        cross_commands = [["list"], ["doctor"], *[["resolve", provider_id] for provider_id in PROVIDER_IDS]]
        command_results: list[dict[str, Any]] = []
        for arguments in cross_commands:
            checked = _run_bounded(
                [Path(sys.executable).resolve(strict=True), provider_cli, "--install-root", self.target_root, *arguments],
                cwd=self.target_root,
                timeout=DEFAULT_TIMEOUT_SECONDS,
            )
            command_results.append(
                {
                    "command": " ".join(arguments),
                    "exit_code": checked.returncode,
                    "timed_out": checked.timed_out,
                    "truncated": checked.truncated,
                    "background_processes_started": checked.background_processes_started,
                }
            )
            if checked.returncode != 0 or checked.timed_out or checked.truncated or checked.background_processes_started:
                detail = (checked.stderr or checked.stdout).strip()[-2048:]
                raise ProviderError(f"installed Wizard Provider cross-check failed: {' '.join(arguments)}: {detail}")
        return {
            "status": "pass",
            "provider_ids": list(PROVIDER_IDS),
            "public_skill_count": len(installed_names),
            "provider_brands_public": False,
            "old_archify_path_compatible": (self.managed_root / "archify").is_dir(),
            "provider_cli_checks": command_results,
        }

    def finish(self, runtime: dict[str, Any], cross: dict[str, Any], skill_kinds: dict[str, str]) -> dict[str, Any]:
        receipt = {
            "schema_version": "wuyong-provider-install-receipt/v1",
            "installation_id": self.transaction_id,
            "status": "success",
            "provider_group": PROVIDER_GROUP,
            "provider_install_order": list(PROVIDER_IDS),
            "skill_install_started_after_provider_commit": True,
            "providers": runtime["providers"],
            "skills": [{**row, "install_kind": skill_kinds[row["name"]]} for row in self.skills],
            "migrated_visible_skills": sorted(self.migrated_skill_targets),
            "cross_verification": cross,
            "global_side_effects": [],
            "completed_at": _utc_now(),
        }
        (self.managed_root / INSTALL_RECEIPT).write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        receipt["previous_installation_snapshot"] = (
            "retained-one-generation" if self._promote_previous_snapshot() else "unavailable-first-install"
        )
        (self.managed_root / INSTALL_RECEIPT).write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self._cleanup_success()
        return receipt

    def _cleanup_success(self) -> None:
        if self.transaction_root.is_dir():
            shutil.rmtree(self.transaction_root)
        lock = self.managed_root / INSTALL_LOCK
        if lock.is_dir():
            lock.rmdir()

    def rollback(self, error: BaseException) -> dict[str, Any]:
        problems: list[str] = []
        stable_previous = self.managed_root / PREVIOUS_INSTALL
        old_previous = self.backup_root / "previous-install-generation"
        if self.previous_snapshot_promoted or self.old_previous_snapshot_present:
            try:
                if _lexists(stable_previous):
                    failed = self.transaction_root / "failed-new" / PREVIOUS_INSTALL
                    failed.parent.mkdir(parents=True, exist_ok=True)
                    _atomic_replace(stable_previous, failed)
                if self.old_previous_snapshot_present and _lexists(old_previous):
                    _atomic_replace(old_previous, stable_previous)
            except Exception as exc:
                problems.append(f"previous installation snapshot rollback failed: {exc}")
        if self.committed_skills:
            for name, target in reversed(list(self.skill_targets.items())):
                backup = self.backup_root / "skills" / name
                try:
                    if _lexists(target):
                        failed = self.transaction_root / "failed-new" / "skills" / name
                        failed.parent.mkdir(parents=True, exist_ok=True)
                        os.replace(target, failed)
                    if _lexists(backup):
                        os.replace(backup, target)
                except Exception as exc:
                    problems.append(f"Skill rollback failed for {name}: {exc}")
            for name, target in reversed(list(self.migrated_skill_targets.items())):
                backup = self.backup_root / "skills-migrated" / name
                try:
                    if _lexists(target):
                        problems.append(f"visible Skill rollback target unexpectedly exists: {target}")
                    elif _lexists(backup):
                        os.replace(backup, target)
                except Exception as exc:
                    problems.append(f"visible Skill rollback failed for {name}: {exc}")
        if self.committed_providers:
            for spec in reversed(self.specs):
                target = self.provider_targets.get(spec.provider_id)
                relative = Path("providers") / ("archify" if spec.provider_id == "archify" else spec.provider_id) / ("" if spec.provider_id == "archify" else spec.lock_id)
                backup = self.backup_root / relative
                try:
                    if target is not None and _lexists(target):
                        failed = self.transaction_root / "failed-new" / "providers" / spec.provider_id
                        failed.parent.mkdir(parents=True, exist_ok=True)
                        os.replace(target, failed)
                    if target is not None and _lexists(backup):
                        target.parent.mkdir(parents=True, exist_ok=True)
                        os.replace(backup, target)
                except Exception as exc:
                    problems.append(f"Provider rollback failed for {spec.provider_id}: {exc}")
            for name, existed in ((RUNTIME_MANIFEST, self.old_runtime_present), (INSTALL_RECEIPT, self.old_receipt_present)):
                target = self.managed_root / name
                backup = self.backup_root / "metadata" / name
                try:
                    if _lexists(target):
                        target.unlink()
                    if existed and _lexists(backup):
                        os.replace(backup, target)
                except Exception as exc:
                    problems.append(f"metadata rollback failed for {name}: {exc}")
            metadata_root = self.managed_root / "metadata"
            metadata_backup = self.backup_root / "metadata-directory"
            try:
                if _lexists(metadata_root):
                    if metadata_root.is_dir() and not _is_indirect(metadata_root):
                        shutil.rmtree(metadata_root)
                    else:
                        raise ProviderError("active Provider identity metadata is indirect")
                if self.old_metadata_present and _lexists(metadata_backup):
                    os.replace(metadata_backup, metadata_root)
            except Exception as exc:
                problems.append(f"identity metadata rollback failed: {exc}")
        failure = {
            "schema_version": "wuyong-provider-install-failure/v1",
            "installation_id": self.transaction_id,
            "status": "rolled-back" if not problems else "rollback-incomplete",
            "target_root": str(self.target_root.resolve(strict=True)),
            "error": str(error),
            "rollback_problems": list(problems),
            "failed_at": _utc_now(),
        }
        written_receipts: list[Path] = []
        transaction_receipt = self.transaction_root / "failure-receipt.json"
        try:
            transaction_receipt.write_text(json.dumps(failure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            written_receipts.append(transaction_receipt)
        except Exception as exc:
            problems.append(f"transaction failure receipt could not be written: {exc}")
        durable = self.managed_root / f"provider-install-failure-{self.transaction_id}.json"
        try:
            durable.write_text(json.dumps(failure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            written_receipts.append(durable)
            _retain_owned_failure_receipts(
                self.managed_root,
                prefix="provider-install-failure",
                schema_version="wuyong-provider-install-failure/v1",
                identifier_field="installation_id",
                target_root=self.target_root,
            )
        except Exception as exc:
            problems.append(f"durable failure receipt could not be written or retained: {exc}")
        failure["status"] = "rolled-back" if not problems else "rollback-incomplete"
        failure["rollback_problems"] = list(problems)
        for written in written_receipts:
            try:
                written.write_text(json.dumps(failure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except Exception as exc:
                problems.append(f"failure receipt final status could not be written to {written}: {exc}")
        failure["status"] = "rolled-back" if not problems else "rollback-incomplete"
        failure["rollback_problems"] = list(problems)
        lock = self.managed_root / INSTALL_LOCK
        if not problems and self.transaction_root.is_dir():
            shutil.rmtree(self.transaction_root)
        if not problems and lock.is_dir():
            lock.rmdir()
        return failure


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
    except Exception as exc:
        return {"status": "unavailable", "reason": str(exc), "providers": [], "runtime_manifest": str(runtime_path)}
    results: list[dict[str, Any]] = []
    for provider_spec in specs:
        provider_id = provider_spec.provider_id
        status = "healthy"
        warnings: list[str] = []
        try:
            resolver.resolve_provider(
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
        provider_cli = ROOT / "wuyong-task-wizard" / "scripts" / "provider_cli.py"
        checked = _run_bounded(
            [Path(sys.executable).resolve(strict=True), provider_cli, "--install-root", target_root, "doctor"],
            cwd=target_root,
            timeout=DEFAULT_TIMEOUT_SECONDS,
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
    overall = "pass" if len(results) == 4 and all(row["status"] == "healthy" for row in results) else "partial"
    return {
        "status": overall,
        "providers": results,
        "runtime_manifest": str(runtime_path),
        **({"doctor": doctor_result} if doctor_result is not None else {}),
    }


def _legacy_bootstrap(scope: str, mode: str, offline: bool, output_format: str) -> None:
    if not LEGACY_BOOTSTRAP.is_file():
        raise ProviderError("legacy CLI-Anything/Ralph compatibility bootstrap is missing")
    argv = [Path(sys.executable).resolve(strict=True), LEGACY_BOOTSTRAP, "--mode", mode, "--scope", scope, "--format", output_format]
    if offline:
        argv.append("--offline")
    result = _run_bounded(argv, cwd=ROOT, timeout=DEFAULT_TIMEOUT_SECONDS)
    if result.returncode != 0 or result.timed_out or result.truncated or result.background_processes_started:
        raise ProviderError(f"legacy CLI-Anything/Ralph compatibility bootstrap failed: {result.stderr or result.stdout}")


def _preflight(
    specs: list[ProviderSpec],
    *,
    prepared_root: Path | None,
    offline_cache: Path | None,
) -> Path:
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
        if offline_cache is not None:
            if not offline_cache.is_dir() or _is_indirect(offline_cache):
                raise ProviderError(f"offline cache is unavailable or indirect: {offline_cache}")
            for spec in specs:
                _artifact_from_cache(spec, offline_cache)
            if not (offline_cache / "npm-cache").is_dir():
                raise ProviderError("offline cache is missing the CodeGraph npm cache")
    for spec in specs:
        if not spec.version or not str(spec.lock.get("git_commit") or spec.lock.get("artifact_sha256_or_registry_integrity") or ""):
            raise ProviderError(f"{spec.provider_id}: active lock lacks exact source identity")
    return node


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


def install(
    args: argparse.Namespace,
    *,
    contracts: tuple[dict[str, Any], dict[str, Any], dict[str, Any], list[ProviderSpec]] | None = None,
    snapshot_repository_contracts: tuple[Path, Path] | None = None,
) -> dict[str, Any]:
    catalog, lock, compatibility, specs = contracts if contracts is not None else load_contracts()
    target_root = _resolve_target_root(args.scope, args.target_root)
    if target_root is None:
        return {"status": "repo-scope-guidance", "provider_source": str(ROOT), "writes": []}
    prepared = Path(args.prepared_provider_root).resolve(strict=True) if args.prepared_provider_root else None
    offline_cache = Path(args.offline_cache).resolve(strict=True) if args.offline_cache else None
    node = _preflight(specs, prepared_root=prepared, offline_cache=offline_cache)
    _preflight_target(target_root)
    skills = _parse_public_skills() if args.install_skills else []
    if args.install_skills and len(skills) != 8:
        raise ProviderError(f"standard install requires exactly 8 public Skills; found {len(skills)}")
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
    transaction.begin()
    try:
        transaction.capture_previous_installation()
        transaction.stage_providers(prepared, offline_cache, node)
        transaction.verify_providers()
        # Preserve the existing CLI-Anything/Ralph semantics only after every
        # required code-intelligence Provider has staged and passed its
        # handshake.  Their compatibility bootstrap remains separately
        # transactional and cannot cause public Skill installation to start.
        if not args.skip_legacy_providers:
            _legacy_bootstrap(args.scope, "ensure", bool(offline_cache), args.format)
        runtime = transaction.commit_providers()
        skill_kinds: dict[str, str] = {}
        if args.install_skills:
            skill_kinds = transaction.stage_skills()
            transaction.commit_skills()
        cross = transaction.cross_verify() if args.install_skills else {"status": "not-requested"}
        return transaction.finish(runtime, cross, skill_kinds)
    except Exception as exc:
        failure = transaction.rollback(exc)
        raise ProviderError(json.dumps(failure, ensure_ascii=False)) from exc


def plan(args: argparse.Namespace) -> dict[str, Any]:
    catalog, lock, _compatibility, specs = load_contracts()
    target = _resolve_target_root(args.scope, args.target_root)
    skills = _parse_public_skills() if args.install_skills else []
    return {
        "status": "dry-run",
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
    if args.install_skills:
        expected = _parse_public_skills()
        installed = [row["name"] for row in expected if (target / row["name"] / "SKILL.md").is_file()]
        report["skills"] = {"expected": len(expected), "installed": len(installed), "names": installed}
        if len(installed) != len(expected):
            report["status"] = "partial"
    report["writes"] = []
    return report


def historical_rollback(args: argparse.Namespace) -> dict[str, Any]:
    """Atomically restore the one retained Provider-and-Skill generation."""
    if not args.target_root:
        raise ProviderError("rollback requires an explicit --target-root")
    target_root = Path(os.path.abspath(Path(args.target_root).expanduser()))
    if not target_root.is_dir() or _is_indirect(target_root):
        raise ProviderError("rollback target root is missing, indirect or not a directory")
    _preflight_target(target_root)
    managed_root = target_root / MANAGED_DIRECTORY
    if not managed_root.is_dir() or _is_indirect(managed_root):
        raise ProviderError("rollback requires an existing plain managed Provider root")
    skills = _parse_public_skills()
    lock_path = managed_root / INSTALL_LOCK
    lock_path.mkdir()
    transaction_id = uuid.uuid4().hex
    transaction_root = managed_root / f".rollback-{transaction_id}"
    transaction_root.mkdir()
    (transaction_root / TRANSACTION_MARKER).write_text(
        json.dumps({
            "schema_version": "wuyong-provider-rollback-transaction/v1",
            "transaction_id": transaction_id,
            "target_root": str(target_root.resolve(strict=True)),
            "created_at": _utc_now(),
        }, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    contract_lock = CONTRACT_TRANSACTION_ROOT / CONTRACT_ACTIVATION_LOCK
    contract_lock_inherited = bool(getattr(args, "contract_lock_owned", False))
    if not contract_lock_inherited:
        if _lexists(contract_lock):
            shutil.rmtree(transaction_root)
            lock_path.rmdir()
            raise ProviderError("another Provider contract activation or rollback is active")
        contract_lock.mkdir()
    repository_transaction_root = (
        CONTRACT_TRANSACTION_ROOT / f".provider-contract-rollback-{transaction_id}"
    )
    repository_transaction_root.mkdir()
    moved: list[tuple[Path, Path | None]] = []
    stable_snapshot = managed_root / PREVIOUS_INSTALL
    old_snapshot_backup = transaction_root / "retained-previous-generation"
    snapshot_old_moved = False
    snapshot_swapped = False
    problems: list[str] = []
    repository_contracts_moved: list[tuple[Path, Path]] = []
    try:
        active = _active_installation(target_root, skills)
        if active is None:
            raise ProviderError("rollback requires an active managed installation")
        current_id = active["installation_id"]
        active_runtime = _load_json(Path(str(active["runtime_path"])), "active Provider runtime")
        repository_catalog, repository_lock, repository_compatibility, _repository_specs = load_contracts()
        if (
            active_runtime.get("catalog_digest") != _canonical_digest(repository_catalog)
            or active_runtime.get("lock_digest") != _canonical_digest(repository_lock)
            or active_runtime.get("compatibility_digest") != _canonical_digest(repository_compatibility)
        ):
            raise ProviderError("rollback requires the repository active contracts to bind the active installation")
        previous = _load_previous_snapshot(stable_snapshot, target_root, current_id, skills)
        previous_id = str(previous["previous_installation_id"])

        # Preserve the exact current combination as the only future generation,
        # but bind it to the installation that will become active after restore.
        current_snapshot = transaction_root / "current-installation-snapshot"
        captured = _capture_installation_snapshot(
            target_root,
            current_snapshot,
            skills,
            active_installation_id=previous_id,
        )
        if captured is None or captured.get("previous_installation_id") != current_id:
            raise ProviderError("current installation could not be captured for rollback recovery")

        restore_stage = transaction_root / "restore-stage"
        restore_stage.mkdir()
        restore_items: list[tuple[Path, Path]] = []
        for row in previous["providers"]:
            staged = restore_stage / "providers" / str(row["id"])
            _safe_copy_tree(Path(str(row["source"])), staged)
            restore_items.append((Path(str(row["target"])), staged))
        for row in previous["skills"]:
            staged = restore_stage / "skills" / str(row["name"])
            staged.parent.mkdir(parents=True, exist_ok=True)
            if row["kind"] == "directory":
                _safe_copy_tree(Path(str(row["source"])), staged)
            else:
                os.symlink(str(row["link_source"]), staged, target_is_directory=True)
            restore_items.append((Path(str(row["target"])), staged))
        staged_metadata = restore_stage / "metadata"
        _safe_copy_tree(Path(str(previous["metadata_source"])), staged_metadata)
        restore_items.append((managed_root / "metadata", staged_metadata))
        for filename, source_key in ((RUNTIME_MANIFEST, "runtime_source"), (INSTALL_RECEIPT, "receipt_source")):
            staged = restore_stage / filename
            shutil.copy2(Path(str(previous[source_key])), staged)
            restore_items.append((managed_root / filename, staged))
        repository_restore_items: list[tuple[Path, Path]] = []
        for target, source_key in (
            (LOCK_PATH, "repository_lock_source"),
            (COMPATIBILITY_PATH, "repository_compatibility_source"),
        ):
            staged = repository_transaction_root / "staged" / target.name
            staged.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path(str(previous[source_key])), staged)
            repository_restore_items.append((target, staged))

        if os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1" and args.fail_at == "rollback:corrupt-restore-stage":
            first_file = next(path for path in (restore_stage / "providers").rglob("*") if path.is_file())
            first_file.write_bytes(first_file.read_bytes() + b"\ncorrupted-after-copy\n")
        for row in previous["providers"]:
            staged = restore_stage / "providers" / str(row["id"])
            if _tree_identity(staged) != row["identity"]:
                raise ProviderError(f"restore-stage Provider identity mismatch: {row['id']}")
        for row in previous["skills"]:
            staged = restore_stage / "skills" / str(row["name"])
            if row["kind"] == "directory" and _tree_identity(staged) != row["identity"]:
                raise ProviderError(f"restore-stage Skill identity mismatch: {row['name']}")
            if row["kind"] == "repository-symlink" and (
                not staged.is_symlink() or staged.resolve(strict=True) != Path(str(row["link_source"])).resolve(strict=True)
            ):
                raise ProviderError(f"restore-stage Skill link identity mismatch: {row['name']}")
        if _tree_identity(staged_metadata) != previous["metadata_identity"]:
            raise ProviderError("restore-stage identity metadata mismatch")
        if (
            _file_sha256(restore_stage / RUNTIME_MANIFEST) != previous["runtime_sha256"]
            or _file_sha256(restore_stage / INSTALL_RECEIPT) != previous["receipt_sha256"]
        ):
            raise ProviderError("restore-stage runtime or receipt identity mismatch")
        staged_repository_lock = _load_json(repository_restore_items[0][1], "restore-stage Provider Lock")
        staged_repository_compatibility = _load_json(
            repository_restore_items[1][1], "restore-stage Compatibility Matrix"
        )
        validate_contracts(repository_catalog, staged_repository_lock, staged_repository_compatibility)
        previous_runtime = _load_json(restore_stage / RUNTIME_MANIFEST, "restore-stage Provider runtime")
        if (
            previous_runtime.get("lock_digest") != _canonical_digest(staged_repository_lock)
            or previous_runtime.get("compatibility_digest") != _canonical_digest(staged_repository_compatibility)
        ):
            raise ProviderError("restore-stage repository contracts do not bind the restored runtime")

        # Include both active and desired Provider targets.  A prior version can
        # still exist at its versioned path; it is transactionally quarantined
        # before the retained bytes are restored.
        target_candidates = [Path(str(row["source"])) for row in active["providers"]]
        target_candidates.extend(target for target, _stage in restore_items)
        unique_targets: list[Path] = []
        seen_targets: set[str] = set()
        for target in target_candidates:
            key = str(Path(os.path.abspath(target))).casefold() if os.name == "nt" else str(Path(os.path.abspath(target)))
            if key not in seen_targets:
                seen_targets.add(key)
                unique_targets.append(Path(os.path.abspath(target)))
        allowed_skill_targets = {target_root / row["name"] for row in skills}
        for index, target in enumerate(unique_targets):
            is_skill_target = target in allowed_skill_targets
            _relative_target(target, target_root, "rollback target", allow_final_indirect=is_skill_target)
            backup: Path | None = None
            if _lexists(target):
                if _is_indirect(target) and not is_skill_target:
                    raise ProviderError(f"rollback target is unexpectedly indirect: {target}")
                backup = transaction_root / "current-live" / f"{index:03d}"
                backup.parent.mkdir(parents=True, exist_ok=True)
                _atomic_replace(target, backup)
            moved.append((target, backup))

        restored_count = 0
        for target, staged in restore_items:
            target.parent.mkdir(parents=True, exist_ok=True)
            _atomic_replace(staged, target)
            restored_count += 1
            if os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1" and args.fail_at == "rollback:mid-commit" and restored_count == 1:
                raise ProviderError("injected historical rollback mid-commit failure")

        for target, staged in repository_restore_items:
            if not target.is_file() or _is_indirect(target):
                raise ProviderError(f"active repository contract is missing or indirect: {target}")
            backup = repository_transaction_root / "current" / target.name
            backup.parent.mkdir(parents=True, exist_ok=True)
            _atomic_replace(target, backup)
            repository_contracts_moved.append((target, backup))
            _atomic_replace(staged, target)

        restored_catalog, restored_lock, restored_compatibility, _restored_specs = load_contracts()
        if (
            previous_runtime.get("catalog_digest") != _canonical_digest(restored_catalog)
            or previous_runtime.get("lock_digest") != _canonical_digest(restored_lock)
            or previous_runtime.get("compatibility_digest") != _canonical_digest(restored_compatibility)
        ):
            raise ProviderError("restored repository contracts do not match the restored runtime")

        restored = _active_installation(target_root, skills)
        if restored is None or restored.get("installation_id") != previous_id:
            raise ProviderError("restored installation identity does not match the retained snapshot")
        provider_cli = target_root / "wuyong-task-wizard" / "scripts" / "provider_cli.py"
        if not provider_cli.is_file() or _is_indirect(provider_cli):
            raise ProviderError("restored Wizard Provider doctor entry is missing or indirect")
        doctor = _run_bounded(
            [Path(sys.executable).resolve(strict=True), provider_cli, "--install-root", target_root, "doctor"],
            cwd=target_root,
            timeout=DEFAULT_TIMEOUT_SECONDS,
        )
        if doctor.returncode != 0 or doctor.timed_out or doctor.truncated or doctor.background_processes_started:
            raise ProviderError("restored Provider doctor failed")

        _atomic_replace(stable_snapshot, old_snapshot_backup)
        snapshot_old_moved = True
        _atomic_replace(current_snapshot, stable_snapshot)
        snapshot_swapped = True
        _load_previous_snapshot(stable_snapshot, target_root, previous_id, skills)

        receipt = {
            "schema_version": "wuyong-provider-rollback-receipt/v1",
            "rollback_id": transaction_id,
            "status": "success",
            "target_root": str(target_root.resolve(strict=True)),
            "from_installation_id": current_id,
            "to_installation_id": previous_id,
            "retained_generations": 1,
            "repository_active_lock_restored": True,
            "global_side_effects": [],
            "completed_at": _utc_now(),
        }
        receipt_stage = transaction_root / ROLLBACK_RECEIPT
        receipt_stage.write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        receipt_target = managed_root / ROLLBACK_RECEIPT
        if _lexists(receipt_target):
            if _is_indirect(receipt_target) or not receipt_target.is_file():
                raise ProviderError("existing rollback receipt is not a plain managed file")
            existing_receipt = _load_json(receipt_target, "existing rollback receipt")
            if (
                existing_receipt.get("schema_version") != "wuyong-provider-rollback-receipt/v1"
                or existing_receipt.get("target_root") != str(target_root.resolve(strict=True))
            ):
                raise ProviderError("existing rollback receipt ownership is unknown")
        _atomic_replace(receipt_stage, receipt_target)
        shutil.rmtree(transaction_root)
        shutil.rmtree(repository_transaction_root)
        lock_path.rmdir()
        if not contract_lock_inherited:
            contract_lock.rmdir()
        return receipt
    except Exception as exc:
        for index, (target, backup) in enumerate(reversed(repository_contracts_moved)):
            try:
                if _lexists(target):
                    failed = transaction_root / "failed-restore" / "repository-contracts" / f"{index:03d}-{target.name}"
                    failed.parent.mkdir(parents=True, exist_ok=True)
                    _atomic_replace(target, failed)
                if _lexists(backup):
                    _atomic_replace(backup, target)
            except Exception as recovery_exc:
                problems.append(f"repository contract recovery failed for {target}: {recovery_exc}")
        if snapshot_swapped or snapshot_old_moved:
            try:
                failed_snapshot = transaction_root / "failed-restore" / PREVIOUS_INSTALL
                failed_snapshot.parent.mkdir(parents=True, exist_ok=True)
                if _lexists(stable_snapshot):
                    _atomic_replace(stable_snapshot, failed_snapshot)
                if _lexists(old_snapshot_backup):
                    _atomic_replace(old_snapshot_backup, stable_snapshot)
            except Exception as recovery_exc:
                problems.append(f"retained snapshot recovery failed: {recovery_exc}")
        for index, (target, backup) in enumerate(reversed(moved)):
            try:
                if _lexists(target):
                    failed = transaction_root / "failed-restore" / "active" / f"{index:03d}"
                    failed.parent.mkdir(parents=True, exist_ok=True)
                    _atomic_replace(target, failed)
                if backup is not None and _lexists(backup):
                    target.parent.mkdir(parents=True, exist_ok=True)
                    _atomic_replace(backup, target)
            except Exception as recovery_exc:
                problems.append(f"active installation recovery failed for {target}: {recovery_exc}")
        failure = {
            "schema_version": "wuyong-provider-rollback-receipt/v1",
            "rollback_id": transaction_id,
            "status": "current-restored" if not problems else "rollback-incomplete",
            "target_root": str(target_root.resolve(strict=True)),
            "error": str(exc),
            "recovery_problems": problems,
            "failed_at": _utc_now(),
        }
        durable: Path | None = None
        try:
            durable = managed_root / f"provider-rollback-failure-{transaction_id}.json"
            durable.write_text(json.dumps(failure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _retain_owned_failure_receipts(
                managed_root,
                prefix="provider-rollback-failure",
                schema_version="wuyong-provider-rollback-receipt/v1",
                identifier_field="rollback_id",
                target_root=target_root,
            )
        except Exception as receipt_exc:
            problems.append(f"rollback failure receipt could not be written: {receipt_exc}")
        failure["status"] = "current-restored" if not problems else "rollback-incomplete"
        failure["recovery_problems"] = list(problems)
        if durable is not None and durable.is_file() and not _is_indirect(durable):
            try:
                durable.write_text(json.dumps(failure, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            except Exception as receipt_exc:
                problems.append(f"rollback failure receipt final status could not be written: {receipt_exc}")
                failure["status"] = "rollback-incomplete"
                failure["recovery_problems"] = list(problems)
        if not problems:
            if transaction_root.is_dir():
                shutil.rmtree(transaction_root)
            if repository_transaction_root.is_dir():
                shutil.rmtree(repository_transaction_root)
            if lock_path.is_dir():
                lock_path.rmdir()
            if not contract_lock_inherited and contract_lock.is_dir():
                contract_lock.rmdir()
        raise ProviderError(json.dumps(failure, ensure_ascii=False)) from exc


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
            argparse.Namespace(scope="user", target_root=str(candidate_install_root), install_skills=False),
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
        contract_lock = CONTRACT_TRANSACTION_ROOT / CONTRACT_ACTIVATION_LOCK
        if _lexists(contract_lock):
            raise ProviderError("another Provider contract activation is active")
        contract_lock.mkdir()
        contract_transaction = CONTRACT_TRANSACTION_ROOT / f".provider-contract-activation-{uuid.uuid4().hex}"
        contract_transaction.mkdir()
        activated: dict[str, Any] | None = None
        repository_contract_targets: list[Path] = []
        try:
            staged_contracts = contract_transaction / "staged"
            backup_contracts = contract_transaction / "backup"
            staged_contracts.mkdir()
            backup_contracts.mkdir()
            (staged_contracts / LOCK_PATH.name).write_text(
                json.dumps(candidate_lock, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            (staged_contracts / COMPATIBILITY_PATH.name).write_text(
                json.dumps(candidate_compatibility, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            for target in (LOCK_PATH, COMPATIBILITY_PATH):
                if not target.is_file() or _is_indirect(target):
                    raise ProviderError(f"active repository contract is missing or indirect: {target}")
                _atomic_replace(target, backup_contracts / target.name)
                repository_contract_targets.append(target)
                try:
                    _atomic_replace(staged_contracts / target.name, target)
                except Exception:
                    raise
            adopted_catalog, adopted_lock, adopted_compatibility, adopted_specs = load_contracts()
            if (
                _canonical_digest(adopted_lock) != state["candidate_lock_digest"]
                or _canonical_digest(adopted_compatibility) != state["candidate_compatibility_digest"]
            ):
                raise ProviderError("repository candidate contract activation identity mismatch")
            adopted_contract_bundle = (
                adopted_catalog,
                adopted_lock,
                adopted_compatibility,
                adopted_specs,
            )
            activated = install(
                argparse.Namespace(
                    scope=args.scope, target_root=args.target_root, prepared_provider_root=args.prepared_provider_root,
                    offline_cache=args.offline_cache, install_skills=True,
                    install_mode=args.install_mode, skip_legacy_providers=args.skip_legacy_providers,
                    format=args.format, fail_at=args.fail_at, offline=args.offline,
                ),
                contracts=adopted_contract_bundle,
                snapshot_repository_contracts=(
                    backup_contracts / LOCK_PATH.name,
                    backup_contracts / COMPATIBILITY_PATH.name,
                ),
            )
            activated_check = check(
                argparse.Namespace(scope=args.scope, target_root=args.target_root, install_skills=True),
                doctor=True,
            )
            if activated_check.get("status") != "pass":
                raise ProviderError("candidate activation verification failed")
            state.update({
                "status": "activated",
                "activated_at": _utc_now(),
                "activated_installation_id": activated.get("installation_id"),
                "activated_target_root": str(activation_root.resolve(strict=True)),
            })
            (candidate_root / CANDIDATE_STATE).write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
        except Exception as activation_exc:
            try:
                if activated is not None:
                    historical_rollback(
                        argparse.Namespace(
                            target_root=args.target_root,
                            fail_at="",
                            format=args.format,
                            contract_lock_owned=True,
                        )
                    )
                elif repository_contract_targets:
                    for target in reversed(repository_contract_targets):
                        backup = contract_transaction / "backup" / target.name
                        if _lexists(target):
                            failed = contract_transaction / "failed-candidate-contracts" / target.name
                            failed.parent.mkdir(parents=True, exist_ok=True)
                            _atomic_replace(target, failed)
                        if _lexists(backup):
                            _atomic_replace(backup, target)
                    load_contracts()
            except Exception as rollback_exc:
                raise ProviderError(f"candidate activation failed and previous combination recovery was incomplete: {rollback_exc}") from activation_exc
            if contract_transaction.is_dir():
                shutil.rmtree(contract_transaction)
            if contract_lock.is_dir():
                contract_lock.rmdir()
            raise ProviderError(f"candidate activation failed; previous combination restored: {activation_exc}") from activation_exc
        shutil.rmtree(contract_transaction)
        contract_lock.rmdir()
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
    parser.add_argument("action", nargs="?", choices=("install", "check", "dry-run", "doctor", "validate", "check-upstream", "prepare-candidate", "compatibility-test", "activate", "rollback"))
    parser.add_argument("--mode", choices=("ensure", "check", "plan"))
    parser.add_argument("--scope", choices=("user", "codex-home", "repo"), default="user")
    parser.add_argument("--target-root")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--offline-cache")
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


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    action = _effective_action(args)
    if args.offline and not args.offline_cache:
        parser.error("--offline requires --offline-cache")
    try:
        if action == "install":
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
    except ProviderError as exc:
        report = {"status": "blocked", "error": str(exc)}
        print(json.dumps(report, ensure_ascii=True, indent=2) if args.format == "json" else _format_text(report))
        return 1
    print(json.dumps(report, ensure_ascii=True, indent=2) if args.format == "json" else _format_text(report))
    return 0 if report.get("status") not in {"blocked", "partial", "unavailable", "rollback-incomplete"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
