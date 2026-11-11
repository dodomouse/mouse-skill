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


PROVIDER_IDS = ("graphify", "code-review-graph", "codegraph", "archify", "xerj", "moli")
_SHA256 = re.compile(r"(?:sha256:)?[0-9a-f]{64}")
_NEW_MANAGED_MARKERS = (
    "provider-install-receipt.json",
    ".provider-install.lock",
    "metadata",
    "providers",
    "previous-install",
)
_PYTHON_DISTRIBUTION_IDENTITIES: dict[tuple[str, str], dict[str, str]] = {('graphify', '0.9.53'): {'distribution': 'graphifyy',
                          'package_root': 'graphify',
                          'metadata_sha256': '3f3b7f9b0c11968f69311708d7c0a1f3cee188f8c5e502184f61d1d0b21d31a0',
                          'entry_points_sha256': 'ecc8ee5bdee9bd32fa314ef13668ef1484f83df44d44d0ba21a2c063d6a82a43',
                          'payload_sha256': '205b6f2ab02d5a9a9ece9ef3bf1cc34e3175ca8b31c2719e5a19018b388fdeb5'},
 ('code-review-graph', '2.3.8'): {'distribution': 'code-review-graph',
                                  'package_root': 'code_review_graph',
                                  'metadata_sha256': 'b851d7c8ffb98e3139e5e5cad3f7bbf94090f0e1a2806e313589f6e9eb24b901',
                                  'entry_points_sha256': '1a3c31859619659433d8fb2d0bfd78bfe044520278bab46a0432ba2ab885733d',
                                  'payload_sha256': '300ff0944e2bd5d06aaccadcf758756a13769493c83207a951586a2501c1d299'},
 ('graphify', '0.9.90'): {'distribution': 'graphifyy',
                          'package_root': 'graphify',
                          'metadata_sha256': '8f92d2baf41d9af97c976e23c55255a268e1f9b43800485d8776854dd8e34796',
                          'entry_points_sha256': 'ecc8ee5bdee9bd32fa314ef13668ef1484f83df44d44d0ba21a2c063d6a82a43',
                          'payload_sha256': '893f33a7a4e43b53c52b4c1c71a24f8677e216e2b76299f8a5667518dabcde69'},
 ('graphify', '0.9.80'): {'distribution': 'graphifyy',
                          'package_root': 'graphify',
                          'metadata_sha256': 'a9edb9c8c73715830204c03696951a42737fd114e6401b121b21c097f626f13e',
                          'entry_points_sha256': 'ecc8ee5bdee9bd32fa314ef13668ef1484f83df44d44d0ba21a2c063d6a82a43',
                          'payload_sha256': 'd24136f00506d93b9fc09a0f46b9f58d11f8f82b25af1d7e287763ecd8786092'},
 ('code-review-graph', '2.3.9'): {'distribution': 'code-review-graph',
                                  'package_root': 'code_review_graph',
                                  'metadata_sha256': '95cc1d1f9782d76c65f80a6154dcce7d6787273fe59bd60a2ec0ab158b769130',
                                  'entry_points_sha256': '1a3c31859619659433d8fb2d0bfd78bfe044520278bab46a0432ba2ab885733d',
                                  'payload_sha256': 'cc8c51024bf13ed8e28f68b5f1f847cb1c81189b0c1730faa31065dad678fe3c'}}
_PYTHON_DISTRIBUTION_IDENTITIES[('graphify', '0.9.102')] = {'distribution': 'graphifyy', 'package_root': 'graphify', 'metadata_sha256': 'a04f475653abf0cbdea24862448d0af5112300a8a49ea5ba9b8278daabf38ce7', 'entry_points_sha256': 'ecc8ee5bdee9bd32fa314ef13668ef1484f83df44d44d0ba21a2c063d6a82a43', 'payload_sha256': 'd5dfcd071d96ff9b18a5138b23292b24818e2a3ceb552c7757a744b1106b4ca9'}
_PYTHON_DISTRIBUTION_IDENTITIES[('graphify', '0.9.106')] = {'distribution': 'graphifyy', 'package_root': 'graphify', 'metadata_sha256': '497f7ff1958499415278d18671208a2403910c7b963d5d5eaee5a0da1ef13f9c', 'entry_points_sha256': 'ecc8ee5bdee9bd32fa314ef13668ef1484f83df44d44d0ba21a2c063d6a82a43', 'payload_sha256': '8abac3e93c0e22320abab723743b31250a41039737833d83971210ab9e4e51af'}
_PYTHON_PAYLOAD_MAX_FILES = 4096
_PYTHON_PAYLOAD_MAX_BYTES = 64 * 1024 * 1024
_TRANSACTION_MARKERS = (
    ".wuyong-provider-transaction.json",
    ".wuyong-provider-transaction.secondary.json",
)
_MAX_TRANSACTION_MARKER_BYTES = 64 * 1024 * 1024
_MAX_FAILURE_RECEIPT_BYTES = 64 * 1024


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


def _stable_regular_bytes(path: Path, *, maximum: int, label: str) -> bytes:
    """Read a direct regular file while its filesystem identity stays fixed."""

    if _is_indirect(path):
        raise ResolutionError(f"{label} is indirect")
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
            raise ResolutionError(f"{label} is not a direct single-link regular file")
        if before.st_size < 0 or before.st_size > maximum:
            raise ResolutionError(f"{label} exceeds its fixed size limit")
        payload = path.read_bytes()
        after = path.lstat()
    except OSError as exc:
        raise ResolutionError(f"{label} cannot be read safely") from exc
    if (
        _is_indirect(path)
        or not stat.S_ISREG(after.st_mode)
        or after.st_nlink != 1
        or (before.st_dev, before.st_ino, before.st_size)
        != (after.st_dev, after.st_ino, after.st_size)
        or len(payload) != before.st_size
    ):
        raise ResolutionError(f"{label} changed while it was read")
    return payload


def _bounded_json_file(path: Path, *, maximum: int, label: str) -> dict[str, Any]:
    raw = _stable_regular_bytes(path, maximum=maximum, label=label)

    def reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        value: dict[str, Any] = {}
        for key, item in pairs:
            if key in value:
                raise ResolutionError(f"{label} contains duplicate keys")
            value[key] = item
        return value

    try:
        payload = json.loads(raw.decode("utf-8"), object_pairs_hook=reject_duplicates)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ResolutionError(f"{label} is malformed") from exc
    if not isinstance(payload, dict):
        raise ResolutionError(f"{label} is not an object")
    return payload


def _recorded_path_identity(value: Any, path: Path) -> bool:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or any(not isinstance(item, int) for item in value)
    ):
        return False
    try:
        observed = path.lstat()
    except OSError:
        return False
    return value == [int(observed.st_dev), int(observed.st_ino)]


def _canonical_abandoned_verification(
    transaction_root: Path,
    managed_root: Path,
) -> tuple[Path, Path] | None:
    """Recognize one released, identity-bound verification diagnostic.

    This grants no cleanup authority. It only prevents a completed diagnostic
    from masking the historical Archify installation for one compatibility
    cycle. Any ambiguity remains visible as incomplete managed state.
    """

    match = re.fullmatch(r"\.transaction-([0-9a-f]{12})", transaction_root.name)
    if match is None or _is_indirect(transaction_root) or not transaction_root.is_dir():
        return None
    allowed_entries = {
        *_TRANSACTION_MARKERS,
        "cache-view",
        "cache-view-stage",
        "failure-receipt.json",
        "legacy-stage",
        "released-install-lock",
        "s",
        "skill-stage",
    }
    try:
        direct_entries = {child.name for child in transaction_root.iterdir()}
    except OSError:
        return None
    if (
        not set(_TRANSACTION_MARKERS).issubset(direct_entries)
        or not direct_entries <= allowed_entries
    ):
        return None
    try:
        slots = [
            _bounded_json_file(
                transaction_root / name,
                maximum=_MAX_TRANSACTION_MARKER_BYTES,
                label="Provider transaction diagnostic journal",
            )
            for name in _TRANSACTION_MARKERS
        ]
    except ResolutionError:
        return None
    generations = [row.get("journal_generation") for row in slots]
    if (
        any(not isinstance(value, int) or value < 0 for value in generations)
        or len(set(generations)) != len(generations)
    ):
        return None
    marker = slots[generations.index(max(generations))]
    transaction_id = str(marker.get("transaction_id") or "")
    immutable_owner = marker.get("immutable_owner")
    intent = marker.get("provider_verification_intent")
    if (
        marker.get("schema_version") != "wuyong-provider-install-transaction/v1"
        or marker.get("state") != "abandoned-provider-verification"
        or not re.fullmatch(r"[0-9a-f]{32}", transaction_id)
        or transaction_id[:12] != match.group(1)
        or not isinstance(immutable_owner, dict)
        or immutable_owner.get("schema_version") != "wuyong-provider-install-owner/v1"
        or not isinstance(intent, dict)
        or intent.get("phase") != "abandoned-interrupted-output"
        or intent.get("provider_id") not in PROVIDER_IDS
    ):
        return None
    install_root = managed_root.parent
    if (
        Path(os.path.abspath(str(marker.get("target_root") or "")))
        != Path(os.path.abspath(install_root))
        or Path(os.path.abspath(str(marker.get("transaction_root") or "")))
        != Path(os.path.abspath(transaction_root))
        or not _recorded_path_identity(
            marker.get("transaction_root_identity"), transaction_root
        )
        or immutable_owner.get("transaction_id") != transaction_id
        or Path(os.path.abspath(str(immutable_owner.get("target_root") or "")))
        != Path(os.path.abspath(install_root))
        or Path(os.path.abspath(str(immutable_owner.get("transaction_root") or "")))
        != Path(os.path.abspath(transaction_root))
        or immutable_owner.get("lock_nonce") != marker.get("lock_nonce")
        or not _recorded_path_identity(
            immutable_owner.get("transaction_root_identity"), transaction_root
        )
    ):
        return None
    stage_directory = str(intent.get("stage_directory") or "")
    expected_work_root = transaction_root / "s" / stage_directory
    if (
        not stage_directory
        or Path(stage_directory).name != stage_directory
        or Path(os.path.abspath(str(intent.get("work_root") or "")))
        != Path(os.path.abspath(expected_work_root))
        or _is_indirect(expected_work_root)
        or not expected_work_root.is_dir()
    ):
        return None
    if intent.get("compatibility_mode") == "pre-verification-output-intent/v1":
        if (
            intent.get("deletion_authority") is not False
            or not isinstance(intent.get("verification_output_identity"), dict)
            or not isinstance(intent.get("remaining_stage_cleanup_identity"), dict)
        ):
            return None
    else:
        output_policy = intent.get("verification_output_policy")
        if (
            not isinstance(output_policy, dict)
            or Path(os.path.abspath(str(output_policy.get("root") or "")))
            != Path(os.path.abspath(expected_work_root / "verification-state"))
            or output_policy.get("indirect_paths") != "forbidden"
            or output_policy.get("special_files") != "forbidden"
        ):
            return None
    released_root = transaction_root / "released-install-lock"
    released_owner_path = released_root / "owner.json"
    if (
        _is_indirect(released_root)
        or not released_root.is_dir()
        or not _recorded_path_identity(
            immutable_owner.get("lock_root_identity"), released_root
        )
    ):
        return None
    try:
        if {child.name for child in released_root.iterdir()} != {"owner.json"}:
            return None
        released_owner = _bounded_json_file(
            released_owner_path,
            maximum=_MAX_FAILURE_RECEIPT_BYTES,
            label="released Provider transaction owner",
        )
    except (OSError, ResolutionError):
        return None
    if released_owner != immutable_owner:
        return None
    slot_identities = immutable_owner.get("journal_slot_identities")
    if not isinstance(slot_identities, dict) or set(slot_identities) != set(
        _TRANSACTION_MARKERS
    ):
        return None
    for name, slot in zip(_TRANSACTION_MARKERS, slots, strict=True):
        if (
            slot.get("immutable_owner") != immutable_owner
            or slot.get("transaction_id") != transaction_id
            or not _recorded_path_identity(
                slot_identities.get(name), transaction_root / name
            )
        ):
            return None
    local_failure = transaction_root / "failure-receipt.json"
    durable_failure = managed_root / f"provider-install-failure-{transaction_id}.json"
    recorded_failure = marker.get("failure_receipt_identity")
    try:
        failure_bytes = _stable_regular_bytes(
            local_failure,
            maximum=_MAX_FAILURE_RECEIPT_BYTES,
            label="Provider transaction failure receipt",
        )
        durable_bytes = _stable_regular_bytes(
            durable_failure,
            maximum=_MAX_FAILURE_RECEIPT_BYTES,
            label="durable Provider failure receipt",
        )
        failure = json.loads(failure_bytes.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError, ResolutionError):
        return None
    local_metadata = local_failure.lstat()
    if (
        not isinstance(recorded_failure, dict)
        or set(recorded_failure) != {"bytes", "device", "inode", "sha256"}
        or recorded_failure.get("bytes") != len(failure_bytes)
        or recorded_failure.get("device") != int(local_metadata.st_dev)
        or recorded_failure.get("inode") != int(local_metadata.st_ino)
        or recorded_failure.get("sha256")
        != hashlib.sha256(failure_bytes).hexdigest()
        or durable_bytes != failure_bytes
        or not isinstance(failure, dict)
        or failure.get("schema_version") != "wuyong-provider-install-failure/v1"
        or failure.get("installation_id") != transaction_id
        or failure.get("status") != "rolled-back"
        or Path(os.path.abspath(str(failure.get("target_root") or "")))
        != Path(os.path.abspath(install_root))
    ):
        return None
    return transaction_root, durable_failure


def _new_managed_candidate_footprints(managed_root: Path, provider_id: str) -> list[Path]:
    """Find new Provider Manager state that forbids every compatibility fallback.

    The historical Archify installation consists only of ``archify/`` plus
    ``archify.upstream.json``.  Those two paths are intentionally not new-style
    footprints.  Every marker below belongs to the atomic managed Provider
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
        dynamic = [
            child
            for child in managed_root.iterdir()
            if child.name.startswith((".transaction-", ".rollback-", "provider-install-failure-", "provider-rollback-failure-"))
        ]
    except OSError as exc:
        raise ResolutionError(f"managed root cannot be inspected: {managed_root}") from exc
    ignored: set[Path] = set()
    for child in dynamic:
        if child.name.startswith(".transaction-"):
            try:
                abandoned = _canonical_abandoned_verification(child, managed_root)
            except OSError:
                abandoned = None
            if abandoned is not None:
                ignored.update(abandoned)
    footprints.extend(path for path in dynamic if path not in ignored)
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
    if provider_id == "xerj":
        path = Path(__file__).resolve().parent.parent / "local-search" / "xerj_search.py"
        spec = importlib.util.spec_from_file_location("_wuyong_xerj_adapter", path)
        if spec is None or spec.loader is None:
            raise ResolutionError("XERJ local-search adapter is unavailable")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return str(module.ADAPTER_VERSION)
    names = {"graphify": "graphify_adapter.py", "code-review-graph": "code_review_graph_adapter.py", "codegraph": "codegraph_adapter.py", "archify": "archify_adapter.py", "moli": "moli_adapter.py"}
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


def _normalized_distribution_name(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).casefold()


def _bounded_file_sha256(path: Path, *, maximum_bytes: int) -> tuple[str, int]:
    size = path.stat().st_size
    if size < 0 or size > maximum_bytes:
        raise ResolutionError(f"managed Python distribution file exceeds its identity budget: {path}")
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while chunk := handle.read(65536):
            total += len(chunk)
            if total > maximum_bytes:
                raise ResolutionError(f"managed Python distribution file grew beyond its identity budget: {path}")
            digest.update(chunk)
    return digest.hexdigest(), total


def _python_site_packages(runtime_root: Path) -> Path:
    venv_root = _safe_existing(str(runtime_root / "venv"), runtime_root, regular_file=False)
    candidates: list[Path] = []
    windows_candidate = venv_root / "Lib" / "site-packages"
    if windows_candidate.is_dir():
        candidates.append(_safe_existing(str(windows_candidate), runtime_root, regular_file=False))
    library_root = venv_root / "lib"
    if library_root.is_dir():
        _safe_existing(str(library_root), runtime_root, regular_file=False)
        for child in sorted(library_root.iterdir(), key=lambda item: item.name.casefold()):
            candidate = child / "site-packages"
            if child.name.startswith("python") and candidate.is_dir():
                candidates.append(_safe_existing(str(candidate), runtime_root, regular_file=False))
    unique = sorted(set(candidates), key=str)
    if len(unique) != 1:
        raise ResolutionError("managed Python runtime must contain exactly one direct site-packages directory")
    return unique[0]


def _metadata_identity(metadata_path: Path) -> tuple[str, str]:
    if metadata_path.stat().st_size > 2 * 1024 * 1024:
        raise ResolutionError("managed Python distribution METADATA exceeds its identity budget")
    raw = metadata_path.read_bytes()
    if len(raw) > 2 * 1024 * 1024:
        raise ResolutionError("managed Python distribution METADATA exceeds its identity budget")
    name = ""
    version = ""
    for line in raw.decode("utf-8", errors="strict").splitlines():
        if line.startswith("Name: ") and not name:
            name = line[6:].strip()
        elif line.startswith("Version: ") and not version:
            version = line[9:].strip()
        if name and version:
            break
    if not name or not version:
        raise ResolutionError("managed Python distribution METADATA is incomplete")
    return name, version


def _checked_python_distribution(
    runtime_root: Path,
    provider_id: str,
    version: str,
    catalog_row: Mapping[str, Any],
) -> dict[str, str]:
    identity = _PYTHON_DISTRIBUTION_IDENTITIES.get((provider_id, version))
    if not identity:
        raise ResolutionError(f"managed Python distribution has no audited payload identity: {provider_id}@{version}")
    package_identity = catalog_row.get("package_identity")
    catalog_distribution = (
        str(package_identity.get("name") or "")
        if isinstance(package_identity, Mapping)
        else ""
    )
    if _normalized_distribution_name(catalog_distribution) != _normalized_distribution_name(identity["distribution"]):
        raise ResolutionError(f"managed Python distribution disagrees with the Provider Catalog: {provider_id}")

    site_packages = _python_site_packages(runtime_root)
    matches: list[tuple[Path, Path, Path]] = []
    for child in sorted(site_packages.glob("*.dist-info"), key=lambda item: item.name.casefold()):
        if not child.is_dir():
            continue
        dist_info = _safe_existing(str(child), runtime_root, regular_file=False)
        metadata = _safe_existing(str(dist_info / "METADATA"), runtime_root, regular_file=True)
        metadata_name, metadata_version = _metadata_identity(metadata)
        if (
            _normalized_distribution_name(metadata_name)
            == _normalized_distribution_name(identity["distribution"])
            and metadata_version == version
        ):
            entry_points = _safe_existing(
                str(dist_info / "entry_points.txt"), runtime_root, regular_file=True
            )
            matches.append((dist_info, metadata, entry_points))
    if len(matches) != 1:
        raise ResolutionError(f"managed Python distribution identity is absent or duplicated: {provider_id}")
    dist_info, metadata, entry_points = matches[0]
    metadata_digest, _ = _bounded_file_sha256(metadata, maximum_bytes=2 * 1024 * 1024)
    entry_points_digest, _ = _bounded_file_sha256(entry_points, maximum_bytes=64 * 1024)
    if metadata_digest != identity["metadata_sha256"] or entry_points_digest != identity["entry_points_sha256"]:
        raise ResolutionError(f"managed Python distribution metadata digest mismatch: {provider_id}")

    package_root = _safe_existing(
        str(site_packages / identity["package_root"]), runtime_root, regular_file=False
    )
    payload: dict[str, str] = {}
    total_bytes = 0
    for current, directories, files in os.walk(package_root, topdown=True, followlinks=False):
        current_path = Path(current)
        kept: list[str] = []
        for name in sorted(directories):
            _safe_existing(str(current_path / name), runtime_root, regular_file=False)
            if name == "__pycache__":
                continue
            kept.append(name)
        directories[:] = kept
        for name in sorted(files):
            file_path = _safe_existing(str(current_path / name), runtime_root, regular_file=True)
            if name.endswith((".pyc", ".pyo")):
                continue
            if file_path.stat().st_nlink != 1:
                raise ResolutionError(f"managed Python distribution contains a linked payload file: {file_path}")
            remaining = _PYTHON_PAYLOAD_MAX_BYTES - total_bytes
            digest, size = _bounded_file_sha256(file_path, maximum_bytes=max(remaining, 0))
            total_bytes += size
            relative = file_path.relative_to(site_packages).as_posix()
            payload[relative] = digest
            if len(payload) > _PYTHON_PAYLOAD_MAX_FILES:
                raise ResolutionError("managed Python distribution exceeds its file identity budget")
    payload_digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    if not payload or payload_digest != identity["payload_sha256"]:
        raise ResolutionError(f"managed Python distribution payload digest mismatch: {provider_id}")
    return {
        "distribution": identity["distribution"],
        "distribution_root": str(package_root),
        "distribution_metadata": str(metadata),
        "distribution_metadata_sha256": metadata_digest,
        "distribution_entry_points_sha256": entry_points_digest,
        "distribution_payload_sha256": payload_digest,
    }


def _fixture_payload_identity(runtime_root: Path) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    total = 0
    for path in sorted(runtime_root.rglob("*"), key=lambda item: item.as_posix()):
        if path.name == ".wuyong-provider-receipt.json":
            continue
        if _is_indirect(path):
            raise ResolutionError(f"prepared Provider fixture contains indirection: {path}")
        if path.is_dir():
            continue
        if not path.is_file() or path.stat().st_nlink != 1:
            raise ResolutionError(f"prepared Provider fixture contains a linked or special file: {path}")
        digest, size = _bounded_file_sha256(
            path, maximum_bytes=max(_PYTHON_PAYLOAD_MAX_BYTES - total, 0)
        )
        total += size
        rows.append(
            {
                "path": path.relative_to(runtime_root).as_posix(),
                "bytes": size,
                "sha256": digest,
            }
        )
        if len(rows) > 1024:
            raise ResolutionError("prepared Provider fixture exceeds its file identity budget")
    return {
        "file_count": len(rows),
        "total_bytes": total,
        "manifest_digest": _canonical_digest(rows),
    }


def _checked_prepared_fixture(
    runtime_root: Path,
    executable: Path,
    provider_id: str,
    version: str,
    source_revision: str,
    receipt: Mapping[str, Any],
) -> dict[str, str] | None:
    marker = runtime_root / "provider-package.json"
    if os.environ.get("WUYONG_PROVIDER_TEST_MODE") != "1" or not marker.is_file():
        return None
    marker = _safe_existing(str(marker), runtime_root, regular_file=True)
    try:
        payload = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ResolutionError("prepared Provider fixture marker is malformed") from exc
    if not isinstance(payload, Mapping) or set(payload) - {
        "schema_version",
        "provider_id",
        "version",
        "source_revision",
        "executable",
        "interpreter",
        "library_entry",
        "library_entry_sha256",
    }:
        raise ResolutionError("prepared Provider fixture marker has unknown fields")
    if (
        payload.get("schema_version") != "wuyong-prepared-provider/v1"
        or payload.get("provider_id") != provider_id
        or str(payload.get("version") or "") != version
        or str(payload.get("source_revision") or "") != source_revision
        or payload.get("interpreter") != "python"
    ):
        raise ResolutionError("prepared Provider fixture identity mismatch")
    marker_executable = _safe_existing(
        str(payload.get("executable") or ""), runtime_root, regular_file=True
    )
    if marker_executable != executable:
        raise ResolutionError("prepared Provider fixture executable identity mismatch")
    detail = receipt.get("detail")
    expected_identity = detail.get("payload_identity") if isinstance(detail, Mapping) else None
    actual_identity = _fixture_payload_identity(runtime_root)
    if expected_identity != actual_identity:
        expected_digest = expected_identity.get("manifest_digest") if isinstance(expected_identity, Mapping) else "missing"
        raise ResolutionError(
            "prepared Provider fixture payload identity mismatch: "
            f"expected={expected_digest}/{expected_identity.get('file_count') if isinstance(expected_identity, Mapping) else 'missing'}, "
            f"actual={actual_identity['manifest_digest']}/{actual_identity['file_count']}"
        )
    return {
        "distribution": "test-fixture",
        "distribution_root": str(runtime_root),
        "distribution_metadata": str(marker),
        "distribution_metadata_sha256": hashlib.sha256(marker.read_bytes()).hexdigest(),
        "distribution_entry_points_sha256": "test-fixture",
        "distribution_payload_sha256": str(actual_identity["manifest_digest"]),
    }


def _checked_native_artifact(executable: Path, lock: Mapping[str, Any]) -> None:
    current_platform = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    current_arch = {"amd64": "x86_64", "x86_64": "x86_64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().casefold(), platform.machine().casefold())
    variants = lock.get("platform_artifacts")
    selected = [item for item in variants if isinstance(item, Mapping) and item.get("platform") == current_platform and item.get("architecture") == current_arch] if isinstance(variants, list) else []
    if len(selected) != 1:
        raise ResolutionError("native Provider has no unique locked native artifact for this host")
    identity = selected[0]
    expected = str(identity.get("executable_sha256") or "")
    if not _SHA256.fullmatch(expected) or executable.stat().st_size != identity.get("executable_size_bytes") or hashlib.sha256(executable.read_bytes()).hexdigest() != expected:
        raise ResolutionError("native Provider executable does not match the locked release artifact")


def _check_host_compatibility(row: Mapping[str, Any], interpreter: str, provider_id: str) -> None:
    current_platform = {"win32": "windows", "darwin": "macos"}.get(sys.platform, "linux")
    current_arch = {"amd64": "x86_64", "x86_64": "x86_64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().casefold(), platform.machine().casefold())
    if current_platform not in row.get("platform", []) or current_arch not in row.get("architecture", []):
        raise ResolutionError(f"provider host platform/architecture is incompatible: {provider_id}")
    constraints = row.get("runtime")
    if provider_id in {"xerj", "moli"}:
        if constraints != {"native": "platform-binary"} or interpreter:
            raise ResolutionError("native Provider requires an interpreter-free native runtime")
        return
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
    return _resolve_provider(
        install_root, provider_id, expected_version=expected_version,
        expected_adapter_version=expected_adapter_version,
        development_override=development_override,
    )


def validate_managed_generation(
    install_root: Path | str,
    provider_id: str,
    *,
    expected_version: str = "",
    expected_adapter_version: str = "",
) -> dict[str, Any]:
    """Validate retained installation bytes without admitting them for execution.

    Snapshot/rollback must bind the generation's own lock, compatibility,
    runtime and receipt. Ordinary resolution additionally requires the current
    repository adapter; this administrative path never enables that runtime.
    """
    return _resolve_provider(
        install_root, provider_id, expected_version=expected_version,
        expected_adapter_version=expected_adapter_version,
        _generation_validation=True,
    )


def _resolve_provider(
    install_root: Path | str,
    provider_id: str,
    *,
    expected_version: str = "",
    expected_adapter_version: str = "",
    development_override: Mapping[str, Any] | None = None,
    _generation_validation: bool = False,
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
        locked = [item for item in lock.get("providers", []) if isinstance(item, Mapping) and item.get("id") == provider_id]
        compatible = [item for item in compatibility.get("entries", []) if isinstance(item, Mapping) and item.get("provider_id") == provider_id]
        catalogued = [item for item in catalog.get("providers", []) if isinstance(item, Mapping) and item.get("id") == provider_id]
        if len(locked) != 1 or len(compatible) != 1 or len(catalogued) != 1:
            raise ResolutionError(f"provider identity metadata is absent or duplicated: {provider_id}")
        locked_adapter_version = str(locked[0].get("adapter_version") or "")
        if not locked_adapter_version or entry.get("adapter_version") != locked_adapter_version:
            raise ResolutionError(f"provider adapter does not match the active lock: {provider_id}")
        local_adapter_version = locked_adapter_version if _generation_validation else _local_adapter_version(provider_id)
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
        native_fixture = _checked_prepared_fixture(runtime_root, executable, provider_id, str(entry["active_version"]), str(entry["provider_source_revision"]), receipt_payload) if provider_id in {"xerj", "moli"} else None
        if native_fixture:
            _check_host_compatibility({**compatible[0], "runtime": {"python": ">=3.10"}}, interpreter, "graphify")
            entry.update(native_fixture)
        else:
            _check_host_compatibility(compatible[0], interpreter, provider_id)
        if provider_id in {"xerj", "moli"} and not native_fixture:
            _checked_native_artifact(executable, locked[0])
            try:
                executable.relative_to(runtime_root)
            except ValueError as exc:
                raise ResolutionError("native Provider executable escapes its runtime root") from exc
            if os.name != "nt" and not os.access(executable, os.X_OK):
                raise ResolutionError("native Provider executable is not executable")
        if provider_id in {"graphify", "code-review-graph"}:
            prepared_fixture = _checked_prepared_fixture(
                runtime_root,
                executable,
                provider_id,
                str(entry["active_version"]),
                str(entry["provider_source_revision"]),
                receipt_payload,
            )
            entry.update(
                prepared_fixture
                or _checked_python_distribution(
                    runtime_root,
                    provider_id,
                    str(entry["active_version"]),
                    catalogued[0],
                )
            )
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
        entry.update({"runtime_root": str(runtime_root), "executable": str(executable), "interpreter": interpreter, "source_revision": entry["provider_source_revision"], "installation_id": runtime["installation_id"], "catalog_digest": runtime["catalog_digest"], "lock_digest": runtime["lock_digest"], "compatibility_digest": runtime["compatibility_digest"], "supported_capabilities": list(compatible[0].get("supported_capabilities") or []), "install_receipt": str(receipt), "resolution": "validated-generation" if _generation_validation else "managed", "install_root": str(install_root)})
        return entry
    if _generation_validation:
        raise ResolutionError("generation validation requires a complete managed runtime")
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
            pointer = {"kind": "installed_companion", "path": ".wuyong-third-party/archify", "manifest": ".wuyong-third-party/archify.upstream.json", "package_subdirectory": "archify", "required_upstream": "tt-a1i/archify", "supported_version": ">=2.15.0,<3.0.2 || =3.1.0 || =3.2.0"}

            def read_legacy_manifest_bytes() -> bytes:
                if validator._is_reparse_point(legacy_manifest) or not legacy_manifest.is_file():
                    raise ResolutionError("legacy Archify manifest is missing or indirect")
                with legacy_manifest.open("rb") as stream:
                    content = stream.read(validator.MAX_MANIFEST_BYTES + 1)
                if len(content) > validator.MAX_MANIFEST_BYTES:
                    raise ResolutionError("legacy Archify manifest exceeds the configured size limit")
                return content

            try:
                verified_manifest_bytes = read_legacy_manifest_bytes()
                validator.validate_candidate(legacy, legacy_manifest, pointer)
                if read_legacy_manifest_bytes() != verified_manifest_bytes:
                    raise ResolutionError("legacy Archify manifest changed during validation")
                verified_manifest = json.loads(verified_manifest_bytes)
            except Exception as exc:
                raise ResolutionError(f"legacy Archify integrity validation failed: {exc}") from exc
            receipt_data = {"provider_version": verified_manifest["package"]["version"], "adapter_version": "legacy",
                            "provider_source_revision": verified_manifest["upstream"]["commit"]}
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
            if read_legacy_manifest_bytes() != verified_manifest_bytes:
                raise ResolutionError("legacy Archify manifest changed after validation")
            legacy_digest = "sha256:" + hashlib.sha256(verified_manifest_bytes).hexdigest()
            return {"id": "archify", "active_version": legacy_version, "provider_source_revision": receipt_data["provider_source_revision"], "source_revision": receipt_data["provider_source_revision"], "runtime_root": str(legacy.resolve()), "executable": str(executable.resolve()), "interpreter": str(node), "interpreter_sha256": hashlib.sha256(node.read_bytes()).hexdigest(), "install_receipt": str(legacy_manifest.resolve()), "adapter_version": legacy_adapter, "health_status": "healthy", "installation_id": "legacy-archify", "catalog_digest": legacy_digest, "lock_digest": legacy_digest, "resolution": "legacy-managed", "install_root": str(install_root)}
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
    if provider_id in {"xerj", "moli"}:
        _checked_native_artifact(executable, locked[0])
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
