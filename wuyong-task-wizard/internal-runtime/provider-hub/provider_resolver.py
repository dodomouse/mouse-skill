#!/usr/bin/env python3
"""只从已核对的 managed runtime 或显式开发覆盖解析 Provider。"""

from __future__ import annotations

import json
import importlib.util
import hashlib
import os
import stat
import sys
import re
import shutil
import subprocess
import platform
from pathlib import Path
from typing import Any, Mapping


class ResolutionError(ValueError):
    pass


PROVIDER_IDS = ("graphify", "code-review-graph", "codegraph", "archify")
_SHA256 = re.compile(r"(?:sha256:)?[0-9a-f]{64}")
_NEW_MANAGED_MARKERS = (
    "provider-install-receipt.json",
    ".provider-install.lock",
    "metadata",
    "providers",
    "previous-install",
)


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _lexists(path: Path) -> bool:
    """Return true for an existing path and for a broken final link."""

    return os.path.lexists(path)


def _is_indirect(path: Path) -> bool:
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(metadata.st_mode) or bool(
        os.name == "nt"
        and getattr(metadata, "st_file_attributes", 0)
        & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _new_managed_candidate_footprints(managed_root: Path, provider_id: str) -> list[Path]:
    """Find new Provider Manager state that forbids every compatibility fallback.

    The historical Archify installation consists only of ``archify/`` plus
    ``archify.upstream.json``.  Those two paths are intentionally not new-style
    footprints.  Every marker below belongs to the atomic four-Provider
    manager, so a missing runtime manifest means that installation is
    incomplete rather than absent.
    """

    if not _lexists(managed_root):
        return []
    if _is_indirect(managed_root):
        raise ResolutionError(f"managed root indirection is forbidden: {managed_root}")
    if not managed_root.is_dir():
        raise ResolutionError(f"managed root is not a directory: {managed_root}")

    footprints = [
        managed_root / name
        for name in _NEW_MANAGED_MARKERS
        if _lexists(managed_root / name)
    ]
    provider_receipts = (
        managed_root / "providers" / provider_id / ".wuyong-provider-receipt.json",
        managed_root / "archify" / ".wuyong-provider-receipt.json",
    )
    footprints.extend(path for path in provider_receipts if _lexists(path))
    try:
        footprints.extend(
            child
            for child in managed_root.iterdir()
            if child.name.startswith((".transaction-", ".rollback-", "provider-install-failure-", "provider-rollback-failure-"))
        )
    except OSError as exc:
        raise ResolutionError(f"managed root cannot be inspected: {managed_root}") from exc
    return sorted(set(footprints), key=lambda path: path.name)


def _reject_indirection(path: Path, root: Path) -> None:
    if _is_indirect(root):
        raise ResolutionError(f"managed root indirection is forbidden: {root}")
    current = root
    relative = path.relative_to(root)
    for part in relative.parts:
        current = current / part
        if _is_indirect(current):
            raise ResolutionError(f"path indirection is forbidden: {current}")


def _safe_existing(path_value: str, root: Path, *, regular_file: bool) -> Path:
    raw = Path(path_value)
    path = raw if raw.is_absolute() else root / raw
    lexical = Path(os.path.abspath(path))
    root = root.resolve(strict=True)
    if not _inside(lexical, root):
        raise ResolutionError(f"runtime path escapes managed root: {path_value}")
    _reject_indirection(lexical, root)
    resolved = lexical.resolve(strict=True)
    if not _inside(resolved, root):
        raise ResolutionError(f"resolved runtime path escapes managed root: {path_value}")
    if regular_file and not resolved.is_file():
        raise ResolutionError(f"managed executable is not a regular file: {resolved}")
    if not regular_file and not resolved.is_dir():
        raise ResolutionError(f"managed runtime root is not a directory: {resolved}")
    return resolved


def load_runtime(install_root: Path | str) -> dict[str, Any]:
    install_lexical = Path(os.path.abspath(install_root))
    if install_lexical.is_symlink() or (os.name == "nt" and getattr(install_lexical.stat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ResolutionError(f"install root indirection is forbidden: {install_lexical}")
    managed_root = install_lexical / ".wuyong-third-party"
    manifest = managed_root / "provider-runtime.json"
    if not _lexists(manifest):
        raise ResolutionError(f"managed runtime manifest is missing: {manifest}")
    _reject_indirection(manifest, managed_root)
    if not manifest.is_file():
        raise ResolutionError(f"managed runtime manifest is not a regular file: {manifest}")
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("schema_version") != "wuyong-provider-runtime/v1" or not payload.get("installation_id"):
        raise ResolutionError("managed runtime manifest is malformed")
    if not _SHA256.fullmatch(str(payload.get("catalog_digest") or "")) or not _SHA256.fullmatch(str(payload.get("lock_digest") or "")) or not _SHA256.fullmatch(str(payload.get("compatibility_digest") or "")):
        raise ResolutionError("managed runtime catalog/lock digest is malformed")
    if not isinstance(payload.get("providers"), list):
        raise ResolutionError("managed runtime providers must be an array")
    if not all(isinstance(item, dict) for item in payload["providers"]):
        raise ResolutionError("managed runtime provider entry is malformed")
    identities = [str(item.get("id") or "") for item in payload["providers"]]
    if len(identities) != len(set(identities)) or any(item not in PROVIDER_IDS for item in identities):
        raise ResolutionError("managed runtime provider identities are unknown or duplicated")
    return payload


def _canonical_digest(value: Any) -> str:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(data).hexdigest()


def _identity_contracts(runtime: Mapping[str, Any], managed_root: Path) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    pointers = runtime.get("identity_metadata")
    if not isinstance(pointers, Mapping) or set(pointers) != {"catalog", "lock", "compatibility"}:
        raise ResolutionError("managed identity metadata pointers are incomplete")
    values = []
    for name in ("catalog", "lock", "compatibility"):
        path = _safe_existing(str(pointers[name]), managed_root, regular_file=True)
        value = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ResolutionError(f"managed {name} metadata is malformed")
        expected = runtime["compatibility_digest" if name == "compatibility" else f"{name}_digest"]
        if _canonical_digest(value) != expected:
            raise ResolutionError(f"managed {name} metadata digest mismatch")
        values.append(value)
    catalog, lock, compatibility = values
    if catalog.get("schema_version") != "wuyong-provider-catalog/v1" or lock.get("schema_version") != "wuyong-provider-lock/v1" or compatibility.get("schema_version") != "wuyong-provider-compatibility-matrix/v1":
        raise ResolutionError("managed identity metadata schema mismatch")
    return catalog, lock, compatibility


def _local_adapter_version(provider_id: str) -> str:
    names = {"graphify": "graphify_adapter.py", "code-review-graph": "code_review_graph_adapter.py", "codegraph": "codegraph_adapter.py", "archify": "archify_adapter.py"}
    path = Path(__file__).resolve().parent / "adapters" / names[provider_id]
    adapter_dir = str(path.parent)
    if adapter_dir not in sys.path:
        sys.path.insert(0, adapter_dir)
    spec = importlib.util.spec_from_file_location(f"_wuyong_resolver_{provider_id.replace('-', '_')}", path)
    if spec is None or spec.loader is None:
        raise ResolutionError(f"provider adapter is unavailable: {provider_id}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return str(module.ADAPTER_VERSION)


def _checked_interpreter(entry: Mapping[str, Any], receipt: Mapping[str, Any], provider_id: str) -> str:
    value = str(entry.get("interpreter") or "")
    expected = str(entry.get("interpreter_sha256") or "")
    if not value:
        if expected or receipt.get("interpreter_sha256") not in {"", None}:
            raise ResolutionError(f"provider interpreter identity mismatch: {provider_id}")
        return ""
    path = Path(value)
    if not path.is_absolute():
        raise ResolutionError(f"provider interpreter path is unsafe: {provider_id}")
    resolved = path.resolve(strict=True)
    if not resolved.is_file() or not _SHA256.fullmatch(expected):
        raise ResolutionError(f"provider interpreter identity is incomplete: {provider_id}")
    actual = hashlib.sha256(resolved.read_bytes()).hexdigest()
    if actual != expected or receipt.get("interpreter_sha256") != actual:
        raise ResolutionError(f"provider interpreter digest mismatch: {provider_id}")
    return str(resolved)


def _check_host_compatibility(row: Mapping[str, Any], interpreter: str, provider_id: str) -> None:
    current_platform = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    current_arch = {"amd64": "x86_64", "x86_64": "x86_64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().casefold(), platform.machine().casefold())
    if current_platform not in row.get("platform", []) or current_arch not in row.get("architecture", []):
        raise ResolutionError(f"provider host platform/architecture is incompatible: {provider_id}")
    constraints = row.get("runtime")
    if not isinstance(constraints, Mapping) or len(constraints) != 1 or not interpreter:
        raise ResolutionError(f"provider runtime constraint is incomplete: {provider_id}")
    runtime_kind, expression = next(iter(constraints.items()))
    result = subprocess.run([interpreter, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=5, check=False)
    match = re.search(rb"(\d+)\.(\d+)(?:\.(\d+))?", result.stdout[:128])
    if result.returncode != 0 or not match:
        raise ResolutionError(f"provider interpreter version is unavailable: {provider_id}")
    version = tuple(int(match.group(index) or 0) for index in (1, 2, 3))
    required = str(expression)
    range_match = re.fullmatch(r">=(\d+)(?:\.(\d+))?(?:\.(\d+))?(?:\s+<(\d+)(?:\.(\d+))?(?:\.(\d+))?)?", required)
    supported = False
    if range_match and runtime_kind in {"python", "node"}:
        lower = tuple(int(range_match.group(index) or 0) for index in (1, 2, 3))
        upper = tuple(int(range_match.group(index) or 0) for index in (4, 5, 6)) if range_match.group(4) else None
        supported = version >= lower and (upper is None or version < upper)
    if not supported:
        raise ResolutionError(f"provider interpreter does not satisfy {runtime_kind} {required}: {provider_id}")


def resolve_provider(
    install_root: Path | str,
    provider_id: str,
    *,
    expected_version: str = "",
    expected_adapter_version: str = "",
    development_override: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    install_lexical = Path(os.path.abspath(install_root))
    if install_lexical.is_symlink() or (os.name == "nt" and getattr(install_lexical.stat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ResolutionError(f"install root indirection is forbidden: {install_lexical}")
    install_root = install_lexical.resolve(strict=True)
    managed_root = install_root / ".wuyong-third-party"
    manifest_path = managed_root / "provider-runtime.json"
    if _lexists(manifest_path):
        runtime = load_runtime(install_root)
        catalog, lock, compatibility = _identity_contracts(runtime, managed_root)
        entries = [item for item in runtime["providers"] if item.get("id") == provider_id]
        if len(entries) != 1:
            raise ResolutionError(f"provider is absent or duplicated in managed runtime: {provider_id}")
        entry = dict(entries[0])
        if entry.get("health_status") not in {"healthy", "pass"}:
            raise ResolutionError(f"provider is not healthy: {provider_id}")
        local_adapter_version = _local_adapter_version(provider_id)
        locked = [item for item in lock.get("providers", []) if isinstance(item, Mapping) and item.get("id") == provider_id]
        compatible = [item for item in compatibility.get("entries", []) if isinstance(item, Mapping) and item.get("provider_id") == provider_id]
        catalogued = [item for item in catalog.get("providers", []) if isinstance(item, Mapping) and item.get("id") == provider_id]
        if len(locked) != 1 or len(compatible) != 1 or len(catalogued) != 1:
            raise ResolutionError(f"provider identity metadata is absent or duplicated: {provider_id}")
        locked_source = locked[0].get("git_commit") or locked[0].get("artifact_sha256_or_registry_integrity")
        if entry.get("active_version") != str(locked[0].get("version") or "") or entry.get("provider_source_revision") != locked_source:
            raise ResolutionError(f"provider runtime does not match the active lock: {provider_id}")
        if compatible[0].get("status") != "supported" or compatible[0].get("provider_version_or_range") != entry.get("active_version") or compatible[0].get("adapter_version") != local_adapter_version:
            raise ResolutionError(f"provider compatibility matrix mismatch: {provider_id}")
        if expected_version and entry.get("active_version") != expected_version:
            raise ResolutionError(f"provider version mismatch: {provider_id}")
        if entry.get("adapter_version") != local_adapter_version or (expected_adapter_version and entry.get("adapter_version") != expected_adapter_version):
            raise ResolutionError(f"provider adapter mismatch: {provider_id}")
        runtime_root = _safe_existing(str(entry.get("runtime_root") or ""), managed_root, regular_file=False)
        executable = _safe_existing(str(entry.get("executable") or ""), managed_root, regular_file=True)
        receipt = _safe_existing(str(entry.get("install_receipt") or ""), managed_root, regular_file=True)
        receipt_payload = json.loads(receipt.read_text(encoding="utf-8"))
        if receipt_payload.get("schema_version") != "wuyong-provider-stage-receipt/v1" or receipt_payload.get("status") != "healthy":
            raise ResolutionError(f"provider receipt status/schema mismatch: {provider_id}")
        if receipt_payload.get("provider_id") != provider_id:
            raise ResolutionError(f"provider receipt identity mismatch: {provider_id}")
        if receipt_payload.get("provider_version") != entry.get("active_version"):
            raise ResolutionError(f"provider receipt version mismatch: {provider_id}")
        executable_digest = hashlib.sha256(executable.read_bytes()).hexdigest()
        if receipt_payload.get("executable_sha256") != executable_digest or entry.get("executable_sha256") != executable_digest:
            raise ResolutionError(f"provider executable digest mismatch: {provider_id}")
        for key in ("adapter_version", "provider_source_revision"):
            if not entry.get(key) or receipt_payload.get(key) != entry.get(key):
                raise ResolutionError(f"provider receipt {key} mismatch: {provider_id}")
        if receipt_payload.get("installation_id") != runtime.get("installation_id") or receipt_payload.get("catalog_digest") != runtime.get("catalog_digest") or receipt_payload.get("lock_digest") != runtime.get("lock_digest"):
            raise ResolutionError(f"provider receipt is not bound to the active installation: {provider_id}")
        interpreter = _checked_interpreter(entry, receipt_payload, provider_id)
        _check_host_compatibility(compatible[0], interpreter, provider_id)
        if provider_id == "codegraph":
            library_entry = _safe_existing(str(entry.get("library_entry") or ""), managed_root, regular_file=True)
            try:
                library_entry.relative_to(runtime_root)
            except ValueError as exc:
                raise ResolutionError("CodeGraph library entry escapes its runtime root") from exc
            library_digest = hashlib.sha256(library_entry.read_bytes()).hexdigest()
            if entry.get("library_entry_sha256") != library_digest or receipt_payload.get("library_entry_sha256") != library_digest:
                raise ResolutionError("CodeGraph library entry digest mismatch")
            entry["library_entry"] = str(library_entry)
            library_interpreter_raw = str(entry.get("library_interpreter") or "")
            if not library_interpreter_raw and os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1":
                library_interpreter = Path(interpreter)
            else:
                library_interpreter = _safe_existing(
                    library_interpreter_raw, managed_root, regular_file=True
                )
                try:
                    library_interpreter.relative_to(runtime_root)
                except ValueError as exc:
                    raise ResolutionError("CodeGraph library interpreter escapes its runtime root") from exc
            library_interpreter_digest = hashlib.sha256(library_interpreter.read_bytes()).hexdigest()
            expected_library_interpreter_digest = entry.get("library_interpreter_sha256") or (
                library_interpreter_digest if os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1" else ""
            )
            receipt_library_interpreter_digest = receipt_payload.get("library_interpreter_sha256") or (
                library_interpreter_digest if os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1" else ""
            )
            if expected_library_interpreter_digest != library_interpreter_digest or receipt_library_interpreter_digest != library_interpreter_digest:
                raise ResolutionError("CodeGraph library interpreter digest mismatch")
            _check_host_compatibility(compatible[0], str(library_interpreter), provider_id)
            entry.update(
                {
                    "library_interpreter": str(library_interpreter),
                    "library_interpreter_sha256": library_interpreter_digest,
                }
            )
            for identity_name in (
                "platform_package_manifest",
                "platform_launcher",
                "platform_cli_entry",
                "platform_kernel",
            ):
                raw_identity = str(entry.get(identity_name) or "")
                if not raw_identity and os.environ.get("WUYONG_PROVIDER_TEST_MODE") == "1":
                    continue
                if not raw_identity:
                    raise ResolutionError(f"CodeGraph {identity_name} identity is missing")
                identity_path = _safe_existing(raw_identity, managed_root, regular_file=True)
                try:
                    identity_path.relative_to(runtime_root)
                except ValueError as exc:
                    raise ResolutionError(f"CodeGraph {identity_name} escapes its runtime root") from exc
                identity_digest = hashlib.sha256(identity_path.read_bytes()).hexdigest()
                if (
                    entry.get(f"{identity_name}_sha256") != identity_digest
                    or receipt_payload.get(f"{identity_name}_sha256") != identity_digest
                ):
                    raise ResolutionError(f"CodeGraph {identity_name} digest mismatch")
                entry[identity_name] = str(identity_path)
            if os.environ.get("WUYONG_PROVIDER_TEST_MODE") != "1":
                for identity_name in ("platform_package", "platform_package_integrity"):
                    value = str(entry.get(identity_name) or "")
                    if not value or receipt_payload.get(identity_name) != value:
                        raise ResolutionError(f"CodeGraph {identity_name} identity mismatch")
        entry.update({"runtime_root": str(runtime_root), "executable": str(executable), "interpreter": interpreter, "source_revision": entry["provider_source_revision"], "installation_id": runtime["installation_id"], "catalog_digest": runtime["catalog_digest"], "lock_digest": runtime["lock_digest"], "compatibility_digest": runtime["compatibility_digest"], "supported_capabilities": list(compatible[0].get("supported_capabilities") or []), "install_receipt": str(receipt), "resolution": "managed", "install_root": str(install_root)})
        return entry
    incomplete = _new_managed_candidate_footprints(managed_root, provider_id)
    if incomplete:
        relative = ", ".join(
            path.relative_to(managed_root).as_posix() for path in incomplete[:8]
        )
        raise ResolutionError(
            "managed Provider candidate is incomplete; runtime manifest is missing "
            f"while managed footprints remain: {relative}"
        )
    # One compatibility cycle for the historical managed Archify location.
    legacy = managed_root / "archify"
    if provider_id == "archify" and legacy.is_dir():
        candidates = [legacy / "archify" / "bin" / "archify.mjs", legacy / "bin" / "archify.mjs", legacy / "bin" / "archify", legacy / "bin" / "archify.cmd", legacy / "archify.js"]
        executable = next((item for item in candidates if item.is_file()), None)
        receipt = legacy / "install-receipt.json"
        legacy_manifest = managed_root / "archify.upstream.json"
        receipt_data: dict[str, Any] | None = None
        if executable and legacy_manifest.is_file():
            validator_path = Path(__file__).resolve().parents[2] / "internal-modules" / "wuyong-diagram-designer" / "scripts" / "bundled_archify_entrypoint.py"
            spec = importlib.util.spec_from_file_location("_wuyong_legacy_archify_validator", validator_path)
            if spec is None or spec.loader is None:
                raise ResolutionError("canonical legacy Archify validator is unavailable")
            validator = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = validator
            spec.loader.exec_module(validator)
            pointer = {"kind": "installed_companion", "path": ".wuyong-third-party/archify", "manifest": ".wuyong-third-party/archify.upstream.json", "package_subdirectory": "archify", "required_upstream": "tt-a1i/archify", "supported_version": ">=2.15.0,<3.0.0"}
            try:
                package_root = validator.validate_candidate(legacy, legacy_manifest, pointer)
            except Exception as exc:
                raise ResolutionError(f"legacy Archify integrity validation failed: {exc}") from exc
            package = json.loads((package_root / "package.json").read_text(encoding="utf-8"))
            receipt_data = {"provider_version": package.get("version"), "adapter_version": "legacy"}
        if executable and receipt_data:
            legacy_version = str(receipt_data.get("provider_version") or receipt_data.get("version") or "")
            legacy_adapter = str(receipt_data.get("adapter_version", "legacy"))
            if expected_version and legacy_version != expected_version:
                raise ResolutionError("legacy Archify version mismatch")
            if expected_adapter_version and legacy_adapter != expected_adapter_version:
                raise ResolutionError("legacy Archify adapter mismatch")
            node_value = shutil.which("node.exe" if os.name == "nt" else "node") or shutil.which("node")
            if not node_value:
                raise ResolutionError("legacy Archify requires an identified Node runtime")
            node = Path(node_value).resolve(strict=True)
            version_run = subprocess.run([node, "--version"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5, check=False)
            match = re.fullmatch(rb"v?(\d+)\.(\d+)\.(\d+)\s*", version_run.stdout)
            if version_run.returncode != 0 or not match or int(match.group(1)) < 18:
                raise ResolutionError("legacy Archify Node runtime does not satisfy >=18")
            legacy_digest = "sha256:" + hashlib.sha256(legacy_manifest.read_bytes()).hexdigest()
            return {"id": "archify", "active_version": legacy_version, "provider_source_revision": "98648ce928d2bda5516ec85b699e0b1ae8530885", "source_revision": "98648ce928d2bda5516ec85b699e0b1ae8530885", "runtime_root": str(legacy.resolve()), "executable": str(executable.resolve()), "interpreter": str(node), "interpreter_sha256": hashlib.sha256(node.read_bytes()).hexdigest(), "install_receipt": str(legacy_manifest.resolve()), "adapter_version": legacy_adapter, "health_status": "healthy", "installation_id": "legacy-archify", "catalog_digest": legacy_digest, "lock_digest": legacy_digest, "resolution": "legacy-managed", "install_root": str(install_root)}
        raise ResolutionError("legacy Archify installation is incomplete")
    if development_override is None:
        raise ResolutionError(f"managed provider runtime is unavailable: {provider_id}")
    repository_root = Path(__file__).resolve().parents[3]
    audit_path = repository_root / "external-projects" / "development-overrides" / f"{provider_id}.json"
    if not audit_path.is_file() or audit_path.is_symlink():
        raise ResolutionError("development override lacks a repository-reviewed audit receipt")
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    if not isinstance(audit, Mapping) or audit.get("schema_version") != "wuyong-provider-development-audit/v1" or audit.get("provider_id") != provider_id or audit.get("status") != "approved":
        raise ResolutionError("development override audit receipt is invalid")
    root = Path(str(audit.get("runtime_root") or "")).resolve(strict=True)
    executable = _safe_existing(str(audit.get("executable") or ""), root, regular_file=True)
    if development_override.get("provider_id") != provider_id or Path(str(development_override.get("runtime_root") or "")).resolve(strict=True) != root or Path(str(development_override.get("executable") or "")).resolve(strict=True) != executable:
        raise ResolutionError("development override does not match its reviewed audit receipt")
    local_adapter_version = _local_adapter_version(provider_id)
    catalog = json.loads((repository_root / "external-projects" / "provider-catalog.json").read_text(encoding="utf-8"))
    lock = json.loads((repository_root / "external-projects" / "provider-lock.json").read_text(encoding="utf-8"))
    compatibility = json.loads((repository_root / "external-projects" / "compatibility-matrix.json").read_text(encoding="utf-8"))
    locked = [item for item in lock.get("providers", []) if isinstance(item, Mapping) and item.get("id") == provider_id]
    compatible = [item for item in compatibility.get("entries", []) if isinstance(item, Mapping) and item.get("provider_id") == provider_id]
    if len(locked) != 1 or len(compatible) != 1 or compatible[0].get("status") != "supported":
        raise ResolutionError("development override has no active compatibility contract")
    locked_source = locked[0].get("git_commit") or locked[0].get("artifact_sha256_or_registry_integrity")
    if audit.get("adapter_version") != local_adapter_version or audit.get("provider_version") != str(locked[0].get("version") or "") or audit.get("provider_source_revision") != locked_source:
        raise ResolutionError("development override identity is incomplete")
    if expected_version and audit.get("provider_version") != expected_version:
        raise ResolutionError("development override version mismatch")
    if expected_adapter_version and audit.get("adapter_version") != expected_adapter_version:
        raise ResolutionError("development override adapter mismatch")
    if hashlib.sha256(executable.read_bytes()).hexdigest() != audit.get("executable_sha256"):
        raise ResolutionError("development override executable digest mismatch")
    interpreter = _checked_interpreter(audit, audit, provider_id)
    _check_host_compatibility(compatible[0], interpreter, provider_id)
    resolved = {**dict(development_override), "id": provider_id, "active_version": audit["provider_version"], "provider_source_revision": locked_source, "source_revision": locked_source, "adapter_version": local_adapter_version, "runtime_root": str(root), "executable": str(executable), "interpreter": interpreter, "installation_id": str(audit.get("audit_id") or "development-audit"), "catalog_digest": _canonical_digest(catalog), "lock_digest": _canonical_digest(lock), "compatibility_digest": _canonical_digest(compatibility), "supported_capabilities": list(compatible[0].get("supported_capabilities") or []), "install_receipt": str(audit_path), "health_status": "healthy", "resolution": "explicit-development-override", "install_root": str(install_root)}
    if provider_id == "codegraph":
        library_entry = _safe_existing(str(audit.get("library_entry") or ""), root, regular_file=True)
        digest = hashlib.sha256(library_entry.read_bytes()).hexdigest()
        if audit.get("library_entry_sha256") != digest:
            raise ResolutionError("development CodeGraph library entry digest mismatch")
        library_interpreter = _safe_existing(str(audit.get("library_interpreter") or ""), root, regular_file=True)
        interpreter_digest = hashlib.sha256(library_interpreter.read_bytes()).hexdigest()
        if audit.get("library_interpreter_sha256") != interpreter_digest:
            raise ResolutionError("development CodeGraph library interpreter digest mismatch")
        _check_host_compatibility(compatible[0], str(library_interpreter), provider_id)
        platform_identities: dict[str, str] = {}
        for identity_name in (
            "platform_package_manifest",
            "platform_launcher",
            "platform_cli_entry",
            "platform_kernel",
        ):
            identity_path = _safe_existing(str(audit.get(identity_name) or ""), root, regular_file=True)
            identity_digest = hashlib.sha256(identity_path.read_bytes()).hexdigest()
            if audit.get(f"{identity_name}_sha256") != identity_digest:
                raise ResolutionError(f"development CodeGraph {identity_name} digest mismatch")
            platform_identities.update({identity_name: str(identity_path), f"{identity_name}_sha256": identity_digest})
        if not audit.get("platform_package") or not audit.get("platform_package_integrity"):
            raise ResolutionError("development CodeGraph platform package identity is incomplete")
        resolved.update({"library_entry": str(library_entry), "library_entry_sha256": digest, "library_interpreter": str(library_interpreter), "library_interpreter_sha256": interpreter_digest, "platform_package": audit["platform_package"], "platform_package_integrity": audit["platform_package_integrity"], **platform_identities})
    return resolved
