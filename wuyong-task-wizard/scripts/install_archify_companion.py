#!/usr/bin/env python3
"""Install the verified Archify snapshot beside the installed Wizard skill."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import time
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Callable


WIZARD_ROOT = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = WIZARD_ROOT.parent
DEFAULT_SOURCE = REPOSITORY_ROOT / "3rd-project" / "archify"
DEFAULT_MANIFEST = REPOSITORY_ROOT / "3rd-project" / "archify.upstream.json"
SNAPSHOT_SCHEMA = "mouse-skill-third-project-snapshot/v1"
ALLOWED_FILE_MODES = {"100644", "100755"}
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_FILE_COUNT = 100_000
MAX_TREE_BYTES = 1024 * 1024 * 1024
MAX_TREE_ENTRIES = MAX_FILE_COUNT * 2
MAX_PACKAGE_METADATA_BYTES = MAX_MANIFEST_BYTES
SUPPORTED_VERSION_MIN = (2, 15, 0)
SUPPORTED_VERSION_MAX = (3, 0, 0)
SUPPORTED_PACKAGE_BIN = "./bin/archify.mjs"
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}
WINDOWS_DIRECTORY_RENAME_DELAYS = (0.05, 0.10, 0.20)
WINDOWS_RETRYABLE_RENAME_ERRORS = {5, 32, 33}


class InstallError(RuntimeError):
    """The managed third-party installation could not be completed safely."""


def _read_regular_bytes(path: Path) -> bytes:
    if _is_reparse_point(path) or not path.is_file():
        raise InstallError(f"Archify snapshot manifest must be a regular file: {path}")
    try:
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            raise InstallError("Archify snapshot manifest exceeds the configured size limit")
        with path.open("rb") as handle:
            raw = handle.read(MAX_MANIFEST_BYTES + 1)
    except OSError as exc:
        raise InstallError(f"Archify snapshot manifest could not be read: {exc}") from exc
    if len(raw) > MAX_MANIFEST_BYTES:
        raise InstallError("Archify snapshot manifest exceeds the configured size limit")
    return raw


def _load_manifest_bytes(path: Path) -> tuple[dict[str, Any], bytes]:
    try:
        raw = _read_regular_bytes(path)
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise InstallError(f"Archify snapshot manifest could not be read: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != SNAPSHOT_SCHEMA:
        raise InstallError("Archify snapshot manifest schema is unsupported")
    return payload, raw


def _load_manifest(path: Path) -> dict[str, Any]:
    return _load_manifest_bytes(path)[0]


def _git_blob_sha1(path: Path, expected_size: int | None = None) -> tuple[str, int]:
    size = path.stat().st_size
    if expected_size is not None and size != expected_size:
        raise InstallError(f"Archify source size changed before hashing: {path}")
    digest = hashlib.sha1(usedforsecurity=False)
    digest.update(f"blob {size}\0".encode("ascii"))
    bytes_read = 0
    with path.open("rb") as handle:
        while True:
            limit = 1024 * 1024
            if expected_size is not None:
                limit = min(limit, expected_size - bytes_read + 1)
            chunk = handle.read(limit)
            if not chunk:
                break
            bytes_read += len(chunk)
            if expected_size is not None and bytes_read > expected_size:
                raise InstallError(f"Archify source grew while hashing: {path}")
            digest.update(chunk)
    if bytes_read != size:
        raise InstallError(f"Archify source changed while hashing: {path}")
    return digest.hexdigest(), size


def _is_reparse_point(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if callable(is_junction) and is_junction():
            return True
        attributes = getattr(path.lstat(), "st_file_attributes", 0)
        return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    except FileNotFoundError:
        return False


def _scan_regular_files(root: Path) -> set[str]:
    if _is_reparse_point(root):
        raise InstallError(f"Archify tree root must not be a link or junction: {root}")
    files: set[str] = set()
    total_bytes = 0
    visited_entries = 0
    pending: list[tuple[Path, PurePosixPath]] = [(root, PurePosixPath())]
    while pending:
        directory, prefix = pending.pop()
        try:
            with os.scandir(directory) as entries:
                for entry in entries:
                    visited_entries += 1
                    if visited_entries > MAX_TREE_ENTRIES:
                        raise InstallError("Archify tree contains too many entries")
                    relative = prefix / entry.name
                    info = entry.stat(follow_symlinks=False)
                    attributes = getattr(info, "st_file_attributes", 0)
                    if entry.is_symlink() or bool(
                        attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                    ):
                        raise InstallError(
                            f"Archify tree contains a link or junction: {relative.as_posix()}"
                        )
                    if stat.S_ISDIR(info.st_mode):
                        pending.append((Path(entry.path), relative))
                    elif stat.S_ISREG(info.st_mode):
                        files.add(relative.as_posix())
                        total_bytes += info.st_size
                        if len(files) > MAX_FILE_COUNT or total_bytes > MAX_TREE_BYTES:
                            raise InstallError("Archify tree exceeds the configured limits")
                    else:
                        raise InstallError(
                            f"Archify tree contains a special entry: {relative.as_posix()}"
                        )
        except OSError as exc:
            raise InstallError(f"Archify tree could not be scanned: {directory}: {exc}") from exc
    return files


def _safe_relative(value: object) -> PurePosixPath:
    text = str(value or "")
    path = PurePosixPath(text)
    if (
        not text
        or "\\" in text
        or "\x00" in text
        or path.is_absolute()
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise InstallError(f"Archify manifest contains an unsafe path: {text!r}")
    for part in path.parts:
        if any(ord(character) < 32 or character in '<>:"|?*' for character in part):
            raise InstallError(f"Archify manifest path is not portable to Windows: {text!r}")
        if part.endswith((" ", ".")):
            raise InstallError(f"Archify manifest path is not portable to Windows: {text!r}")
        if part.split(".", 1)[0].rstrip(" ").upper() in WINDOWS_RESERVED_NAMES:
            raise InstallError(f"Archify manifest uses a reserved Windows name: {text!r}")
    return path


def _validated_file_map(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    snapshot = manifest.get("snapshot") if isinstance(manifest.get("snapshot"), dict) else {}
    files = snapshot.get("files")
    if not isinstance(files, list):
        raise InstallError("Archify snapshot manifest is missing its file identities")
    expected: dict[str, dict[str, Any]] = {}
    portable_names: dict[str, str] = {}
    portable_components: dict[str, str] = {}
    total_bytes = 0
    for item in files:
        if not isinstance(item, dict):
            raise InstallError("Archify snapshot manifest contains a non-object file identity")
        if not isinstance(item.get("path"), str):
            raise InstallError("Archify snapshot manifest contains an invalid file path")
        relative = _safe_relative(item["path"]).as_posix()
        portable = relative.casefold()
        digest = item.get("sha1")
        size = item.get("bytes")
        if relative in expected or portable in portable_names:
            raise InstallError("Archify snapshot manifest contains duplicate file paths")
        prefix = PurePosixPath()
        for part in PurePosixPath(relative).parts:
            prefix /= part
            portable_prefix = prefix.as_posix().casefold()
            prior = portable_components.get(portable_prefix)
            if prior is not None and prior != prefix.as_posix():
                raise InstallError("Archify snapshot manifest contains case-conflicting paths")
            portable_components[portable_prefix] = prefix.as_posix()
        if item.get("mode") not in ALLOWED_FILE_MODES:
            raise InstallError(f"Archify snapshot manifest contains an invalid mode: {relative}")
        if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{40}", digest) is None:
            raise InstallError(f"Archify snapshot manifest contains an invalid hash: {relative}")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise InstallError(f"Archify snapshot manifest contains an invalid size: {relative}")
        expected[relative] = item
        portable_names[portable] = relative
        total_bytes += size
        if len(expected) > MAX_FILE_COUNT or total_bytes > MAX_TREE_BYTES:
            raise InstallError("Archify snapshot exceeds the configured limits")
    return expected


def _version_tuple(value: object) -> tuple[int, int, int]:
    text = str(value or "")
    match = re.fullmatch(r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})", text)
    if match is None:
        raise InstallError(f"Archify package version is invalid: {text!r}")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def _validate_snapshot_contract(
    root: Path,
    manifest: dict[str, Any],
    expected: dict[str, dict[str, Any]],
) -> str:
    upstream = manifest.get("upstream") if isinstance(manifest.get("upstream"), dict) else {}
    package_record = manifest.get("package") if isinstance(manifest.get("package"), dict) else {}
    commit = upstream.get("commit")
    tree = upstream.get("tree")
    if (
        manifest.get("project") != "archify"
        or upstream.get("repository") != "tt-a1i/archify"
        or not isinstance(commit, str)
        or re.fullmatch(r"[0-9a-f]{40}", commit) is None
        or not isinstance(tree, str)
        or re.fullmatch(r"[0-9a-f]{40}", tree) is None
    ):
        raise InstallError("Archify snapshot manifest has an invalid upstream identity")

    if not isinstance(package_record.get("path"), str):
        raise InstallError("Archify snapshot manifest has invalid package metadata")
    package_relative = _safe_relative(package_record["path"])
    if (
        package_relative.as_posix() != "archify/package.json"
        or package_record.get("name") != "archify"
        or package_relative.as_posix() not in expected
    ):
        raise InstallError("Archify snapshot manifest has invalid package metadata")
    package_path = root.joinpath(*package_relative.parts)
    if _is_reparse_point(package_path) or not package_path.is_file():
        raise InstallError("Archify package metadata is missing from the snapshot")
    try:
        if package_path.stat().st_size > MAX_PACKAGE_METADATA_BYTES:
            raise InstallError("Archify package metadata exceeds the configured size limit")
        with package_path.open("rb") as package_handle:
            package_raw = package_handle.read(MAX_PACKAGE_METADATA_BYTES + 1)
        if len(package_raw) > MAX_PACKAGE_METADATA_BYTES:
            raise InstallError("Archify package metadata exceeds the configured size limit")
        package = json.loads(package_raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise InstallError(f"Archify package metadata could not be read: {exc}") from exc
    if not isinstance(package, dict):
        raise InstallError("Archify package metadata must be a JSON object")
    bin_map = package.get("bin") if isinstance(package.get("bin"), dict) else {}
    bin_entry = bin_map.get("archify")
    version = package.get("version")
    if (
        package.get("name") != "archify"
        or package_record.get("version") != version
        or not isinstance(bin_entry, str)
        or package_record.get("bin") != bin_entry
        or bin_entry != SUPPORTED_PACKAGE_BIN
    ):
        raise InstallError("Archify package metadata differs from the snapshot manifest")
    parsed_version = _version_tuple(version)
    if not (SUPPORTED_VERSION_MIN <= parsed_version < SUPPORTED_VERSION_MAX):
        raise InstallError("Archify package version is outside the supported range")
    bin_relative = _safe_relative(bin_entry)
    command_relative = (package_relative.parent / bin_relative).as_posix()
    if command_relative not in expected:
        raise InstallError("Archify command entry is not part of the snapshot")
    return str(version)


def verify_tree(root: Path, manifest: dict[str, Any]) -> dict[str, Any]:
    if manifest.get("schema_version") != SNAPSHOT_SCHEMA:
        raise InstallError("Archify snapshot manifest schema is unsupported")
    upstream = manifest.get("upstream") if isinstance(manifest.get("upstream"), dict) else {}
    snapshot = manifest.get("snapshot") if isinstance(manifest.get("snapshot"), dict) else {}
    if upstream.get("repository") != "tt-a1i/archify":
        raise InstallError("Archify snapshot manifest does not identify the supported upstream")
    expected = _validated_file_map(manifest)
    version = _validate_snapshot_contract(root, manifest, expected)
    actual = _scan_regular_files(root)
    if set(expected) != actual:
        raise InstallError("Archify source file set differs from its snapshot manifest")
    total = 0
    for relative, item in expected.items():
        path = root.joinpath(*PurePosixPath(relative).parts)
        if path.is_symlink():
            raise InstallError(f"Archify source contains an unexpected symbolic link: {relative}")
        digest, size = _git_blob_sha1(path, int(item["bytes"]))
        if digest != item.get("sha1") or size != item.get("bytes"):
            raise InstallError(f"Archify source identity differs: {relative}")
        total += size
    file_count = snapshot.get("file_count")
    total_bytes = snapshot.get("total_bytes")
    if (
        isinstance(file_count, bool)
        or not isinstance(file_count, int)
        or file_count < 0
        or isinstance(total_bytes, bool)
        or not isinstance(total_bytes, int)
        or total_bytes < 0
        or len(expected) != file_count
        or total != total_bytes
    ):
        raise InstallError("Archify snapshot aggregate counts differ")
    return {
        "commit": upstream.get("commit"),
        "tree": upstream.get("tree"),
        "version": version,
        "file_count": len(expected),
        "total_bytes": total,
    }


def _copy_manifest_tree(source: Path, destination: Path, manifest: dict[str, Any]) -> None:
    expected = _validated_file_map(manifest)
    destination.mkdir(parents=True, exist_ok=False)
    try:
        for relative in sorted(expected):
            parts = PurePosixPath(relative).parts
            source_path = source.joinpath(*parts)
            destination_path = destination.joinpath(*parts)
            if _is_reparse_point(source_path) or not source_path.is_file():
                raise InstallError(f"Archify source changed during copy: {relative}")
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            expected_size = int(expected[relative]["bytes"])
            with source_path.open("rb") as input_handle, destination_path.open("xb") as output_handle:
                remaining = expected_size
                while remaining:
                    chunk = input_handle.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise InstallError(f"Archify source shrank during copy: {relative}")
                    output_handle.write(chunk)
                    remaining -= len(chunk)
                if input_handle.read(1):
                    raise InstallError(f"Archify source grew during copy: {relative}")
            if os.name == "nt":
                # Git modes do not encode the Windows read-only attribute.
                # Keep managed copies writable so rollback and later upgrades
                # can remove them without inheriting source filter metadata.
                os.chmod(destination_path, stat.S_IREAD | stat.S_IWRITE)
            else:
                os.chmod(
                    destination_path,
                    0o755 if expected[relative]["mode"] == "100755" else 0o644,
                )
        verify_tree(destination, manifest)
    except BaseException:
        _remove_path(destination)
        raise


def _remove_path(path: Path) -> None:
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction) and is_junction():
        os.rmdir(path)
    elif path.is_symlink():
        path.unlink(missing_ok=True)
    elif path.is_file():
        try:
            path.unlink(missing_ok=True)
        except PermissionError:
            os.chmod(path, stat.S_IWRITE)
            path.unlink(missing_ok=True)
    elif path.exists():
        def remove_readonly(
            function: Callable[[str], object],
            current: str,
            exc_info: tuple[type[BaseException], BaseException, object],
        ) -> None:
            exception = exc_info[1]
            if not isinstance(exception, PermissionError):
                raise exception
            current_path = Path(current)
            if _is_reparse_point(current_path) or current_path.is_symlink():
                raise exception
            os.chmod(current, stat.S_IWRITE)
            function(current)

        shutil.rmtree(path, onerror=remove_readonly)


def _path_identity(path: Path) -> tuple[int, int, int, int]:
    observed = path.lstat()
    return (
        int(observed.st_dev),
        int(observed.st_ino),
        int(observed.st_nlink),
        int(observed.st_mode),
    )


def _direct_directory_identity(path: Path) -> tuple[int, int, int, int]:
    if _is_reparse_point(path) or not path.is_dir():
        raise InstallError(f"Archify managed directory is missing or indirect: {path}")
    identity = _path_identity(path)
    if not stat.S_ISDIR(identity[3]):
        raise InstallError(f"Archify managed path is not a directory: {path}")
    return identity


def _rename_managed_directory(
    source: Path,
    destination: Path,
    *,
    expected_identity: tuple[int, int, int, int] | None = None,
    rename_operation: Callable[[Path, Path], object] | None = None,
    sleep_operation: Callable[[float], object] = time.sleep,
) -> tuple[int, int, int, int]:
    """Rename one verified directory with a narrow Windows filter-driver retry."""

    if source.parent != destination.parent:
        raise InstallError("Archify managed directory rename must stay within one parent")
    identity = _direct_directory_identity(source)
    if expected_identity is not None and identity != expected_identity:
        raise InstallError("Archify managed directory identity changed after verification")
    operation = rename_operation or (lambda current, target: current.rename(target))
    attempts = len(WINDOWS_DIRECTORY_RENAME_DELAYS) + 1
    for attempt in range(attempts):
        if os.path.lexists(destination):
            raise InstallError(f"Archify managed directory destination already exists: {destination}")
        if _direct_directory_identity(source) != identity:
            raise InstallError("Archify managed directory identity changed before rename")
        try:
            operation(source, destination)
        except OSError as exc:
            retryable = (
                os.name == "nt"
                and getattr(exc, "winerror", None)
                in WINDOWS_RETRYABLE_RENAME_ERRORS
            )
            if not retryable or attempt >= len(WINDOWS_DIRECTORY_RENAME_DELAYS):
                raise
            if os.path.lexists(destination):
                raise InstallError(
                    "Archify managed directory destination appeared during rename retry"
                ) from exc
            if _direct_directory_identity(source) != identity:
                raise InstallError(
                    "Archify managed directory identity changed during rename retry"
                ) from exc
            sleep_operation(WINDOWS_DIRECTORY_RENAME_DELAYS[attempt])
            continue
        else:
            break
    return identity


def _publish_manifest_without_overwrite(
    source: Path,
    destination: Path,
    expected_bytes: bytes,
) -> tuple[int, int, int, int]:
    """Publish a staged regular manifest without replacing a concurrent occupant."""

    if source.parent != destination.parent:
        raise InstallError("Archify manifest publish must stay within one parent")
    if _is_reparse_point(source) or not source.is_file():
        raise InstallError("Archify staged manifest is missing or indirect")
    source_identity = _path_identity(source)
    if _read_regular_bytes(source) != expected_bytes:
        raise InstallError("Archify staged manifest content changed before publish")
    if os.path.lexists(destination):
        raise InstallError(
            f"Archify manifest destination already exists: {destination}"
        )
    try:
        if os.name == "nt":
            # Windows rename fails if the destination appears; unlike replace(), it
            # cannot silently clobber a concurrent occupant.
            source.rename(destination)
        else:
            # A same-directory hard link gives POSIX an atomic no-clobber create.
            os.link(source, destination, follow_symlinks=False)
            try:
                source.unlink()
            except BaseException:
                try:
                    destination_identity = _path_identity(destination)
                    if (
                        destination_identity[0] == source_identity[0]
                        and destination_identity[1] == source_identity[1]
                        and destination_identity[3] == source_identity[3]
                    ):
                        destination.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
    except FileExistsError as exc:
        raise InstallError(
            f"Archify manifest destination appeared during publish: {destination}"
        ) from exc
    identity = _path_identity(destination)
    if identity != source_identity:
        raise InstallError("Archify manifest identity changed during publish")
    if _is_reparse_point(destination) or not destination.is_file():
        raise InstallError("published Archify manifest is not a direct regular file")
    if _read_regular_bytes(destination) != expected_bytes:
        raise InstallError("Archify manifest content changed during publish")
    return identity


def _assert_managed_directory_rename_result(
    source: Path,
    destination: Path,
    identity: tuple[int, int, int, int],
) -> None:
    if os.path.lexists(source) or _direct_directory_identity(destination) != identity:
        raise InstallError("Archify managed directory rename result is invalid")


def _write_manifest_staging(path: Path, content: bytes) -> None:
    with path.open("xb") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(path, stat.S_IREAD | stat.S_IWRITE if os.name == "nt" else 0o644)
    if _read_regular_bytes(path) != content:
        raise InstallError("Archify staged manifest content verification failed")


def _install_companion_locked(
    *,
    companion_root: Path,
    source: Path,
    manifest: dict[str, Any],
    manifest_bytes: bytes,
    identity: dict[str, Any],
    mode: str,
) -> dict[str, Any]:
    destination = companion_root / "archify"
    destination_manifest = companion_root / "archify.upstream.json"
    existing_destination = destination.exists() or destination.is_symlink()
    existing_is_link = _is_reparse_point(destination)
    existing_verified_copy = False
    old_destination_identity: tuple[int, int, int, int] | None = None
    old_manifest_identity: tuple[int, int, int, int] | None = None
    old_manifest_bytes: bytes | None = None
    if existing_is_link and mode == "link":
        try:
            if destination.resolve() == source:
                current_link_identity = _path_identity(destination)
                manifest_was_direct = (
                    destination_manifest.is_file()
                    and not _is_reparse_point(destination_manifest)
                )
                current_manifest_identity = (
                    _path_identity(destination_manifest)
                    if manifest_was_direct
                    else None
                )
                current_bytes = (
                    _read_regular_bytes(destination_manifest)
                    if manifest_was_direct
                    else None
                )
                verify_tree(source, manifest)
                if (
                    _path_identity(destination) != current_link_identity
                    or destination.resolve() != source
                ):
                    raise InstallError(
                        "existing Archify link identity changed during verification"
                    )
                if manifest_was_direct:
                    if (
                        not destination_manifest.is_file()
                        or _is_reparse_point(destination_manifest)
                        or _path_identity(destination_manifest)
                        != current_manifest_identity
                        or _read_regular_bytes(destination_manifest) != current_bytes
                    ):
                        raise InstallError(
                            "existing Archify manifest changed during link verification"
                        )
                    if current_bytes == manifest_bytes:
                        kind = (
                            "junction"
                            if getattr(destination, "is_junction", lambda: False)()
                            else "symlink"
                        )
                        return {
                            "status": "current",
                            "install_kind": kind,
                            "path": str(destination),
                            **identity,
                        }
        except OSError:
            pass
    if destination.is_dir() and not existing_is_link:
        try:
            existing_verified_copy = (
                verify_tree(destination, manifest) == identity
                and destination_manifest.is_file()
                and not _is_reparse_point(destination_manifest)
                and _read_regular_bytes(destination_manifest) == manifest_bytes
            )
            if existing_verified_copy and mode == "copy":
                return {"status": "current", "install_kind": "copy", "path": str(destination), **identity}
        except (InstallError, OSError):
            pass
        try:
            old_destination_identity = _direct_directory_identity(destination)
            if _is_reparse_point(destination_manifest) or not destination_manifest.is_file():
                raise InstallError("existing Archify companion manifest is missing or indirect")
            old_manifest_identity = _path_identity(destination_manifest)
            old_manifest_bytes = _read_regular_bytes(destination_manifest)
            installed_manifest = _load_manifest(destination_manifest)
            verify_tree(destination, installed_manifest)
            if (
                _direct_directory_identity(destination) != old_destination_identity
                or _path_identity(destination_manifest) != old_manifest_identity
                or _read_regular_bytes(destination_manifest) != old_manifest_bytes
            ):
                raise InstallError(
                    "existing Archify companion changed during verification"
                )
        except InstallError as exc:
            raise InstallError(
                f"existing Archify companion is not a verified managed installation: {exc}"
            ) from exc
    elif existing_destination:
        try:
            old_destination_identity = _path_identity(destination)
            if _is_reparse_point(destination_manifest) or not destination_manifest.is_file():
                raise InstallError("existing Archify companion manifest is missing or indirect")
            old_manifest_identity = _path_identity(destination_manifest)
            old_manifest_bytes = _read_regular_bytes(destination_manifest)
            installed_manifest = _load_manifest(destination_manifest)
            verify_tree(destination.resolve(), installed_manifest)
            if (
                _path_identity(destination) != old_destination_identity
                or _path_identity(destination_manifest) != old_manifest_identity
                or _read_regular_bytes(destination_manifest) != old_manifest_bytes
            ):
                raise InstallError(
                    "existing Archify companion changed during verification"
                )
        except (InstallError, OSError) as exc:
            raise InstallError(
                f"existing Archify companion is not a verified managed installation: {exc}"
            ) from exc
    elif destination_manifest.exists() or destination_manifest.is_symlink():
        raise InstallError("an orphaned Archify companion manifest already exists")

    token = uuid.uuid4().hex
    staging = companion_root / f".archify-stage-{token}"
    backup = companion_root / f".archify-backup-{token}"
    manifest_staging = companion_root / f".archify-manifest-{token}.json"
    manifest_backup = companion_root / f".archify-manifest-backup-{token}.json"
    install_kind = "copy"
    old_destination = False
    old_manifest = False
    new_destination = False
    new_manifest = False
    new_destination_identity: tuple[int, int, int, int] | None = None
    new_manifest_identity: tuple[int, int, int, int] | None = None
    committed = False
    try:
        if mode == "link":
            try:
                os.symlink(source, staging, target_is_directory=True)
                install_kind = "symlink"
            except OSError:
                if staging.exists() or staging.is_symlink():
                    _remove_path(staging)
                if existing_verified_copy:
                    return {
                        "status": "current",
                        "install_kind": "copy-fallback",
                        "path": str(destination),
                        **identity,
                    }
                _copy_manifest_tree(source, staging, manifest)
                install_kind = "copy-fallback"
        else:
            _copy_manifest_tree(source, staging, manifest)
        _write_manifest_staging(manifest_staging, manifest_bytes)
        if install_kind != "symlink":
            verify_tree(staging, manifest)

        if destination.exists() or destination.is_symlink():
            if old_destination_identity is None:
                raise InstallError(
                    "existing Archify companion has no verified identity"
                )
            if os.name == "nt" and destination.is_dir() and not existing_is_link:
                renamed_identity = _rename_managed_directory(
                    destination,
                    backup,
                    expected_identity=old_destination_identity,
                )
                old_destination = True
                _assert_managed_directory_rename_result(
                    destination,
                    backup,
                    renamed_identity,
                )
            else:
                if _path_identity(destination) != old_destination_identity:
                    raise InstallError(
                        "existing Archify companion identity changed before backup"
                    )
                destination.rename(backup)
                old_destination = True
        if destination_manifest.exists():
            if (
                old_manifest_identity is None
                or old_manifest_bytes is None
                or _is_reparse_point(destination_manifest)
                or not destination_manifest.is_file()
                or _path_identity(destination_manifest) != old_manifest_identity
                or _read_regular_bytes(destination_manifest) != old_manifest_bytes
            ):
                raise InstallError(
                    "existing Archify manifest changed after verification"
                )
            if os.name == "nt":
                os.chmod(destination_manifest, stat.S_IREAD | stat.S_IWRITE)
            if (
                _path_identity(destination_manifest) != old_manifest_identity
                or _read_regular_bytes(destination_manifest) != old_manifest_bytes
            ):
                raise InstallError(
                    "existing Archify manifest changed before backup"
                )
            destination_manifest.rename(manifest_backup)
            old_manifest = True
            if (
                _path_identity(manifest_backup) != old_manifest_identity
                or _read_regular_bytes(manifest_backup) != old_manifest_bytes
            ):
                raise InstallError("Archify old manifest identity changed during backup")
        if os.name == "nt" and staging.is_dir() and not _is_reparse_point(staging):
            renamed_identity = _rename_managed_directory(staging, destination)
            new_destination = True
            new_destination_identity = renamed_identity
            _assert_managed_directory_rename_result(
                staging,
                destination,
                renamed_identity,
            )
        else:
            new_destination_identity = _path_identity(staging)
            staging.rename(destination)
            new_destination = True
            if _path_identity(destination) != new_destination_identity:
                raise InstallError("Archify new companion identity changed during publish")
        new_manifest_identity = _publish_manifest_without_overwrite(
            manifest_staging,
            destination_manifest,
            manifest_bytes,
        )
        new_manifest = True
        if (
            _path_identity(destination_manifest) != new_manifest_identity
            or _read_regular_bytes(destination_manifest) != manifest_bytes
        ):
            raise InstallError("Archify new manifest identity changed during publish")
        if install_kind == "symlink":
            if destination.resolve() != source:
                raise InstallError("installed Archify symbolic link points to an unexpected source")
            verify_tree(source, manifest)
        else:
            verify_tree(destination, manifest)
        committed = True
        cleanup_warnings: list[str] = []
        for old_path in (backup, manifest_backup):
            if old_path.exists() or old_path.is_symlink():
                try:
                    expected_old_identity = (
                        old_destination_identity
                        if old_path == backup
                        else old_manifest_identity
                    )
                    if (
                        expected_old_identity is None
                        or _path_identity(old_path) != expected_old_identity
                    ):
                        raise InstallError(
                            f"old backup identity changed before cleanup: {old_path}"
                        )
                    if (
                        old_path == manifest_backup
                        and old_manifest_bytes is not None
                        and _read_regular_bytes(old_path) != old_manifest_bytes
                    ):
                        raise InstallError(
                            "old manifest backup content changed before cleanup"
                        )
                    _remove_path(old_path)
                except (InstallError, OSError) as exc:
                    cleanup_warnings.append(f"old backup retained at {old_path}: {exc}")
        response = {
            "status": "installed",
            "install_kind": install_kind,
            "path": str(destination),
            **identity,
        }
        if cleanup_warnings:
            response["warnings"] = cleanup_warnings
        return response
    except BaseException as exc:
        if committed:
            raise
        recovery_errors: list[str] = []
        try:
            if (destination.exists() or destination.is_symlink()) and new_destination:
                if (
                    new_destination_identity is None
                    or _path_identity(destination) != new_destination_identity
                ):
                    raise InstallError(
                        "new companion identity changed; refusing recovery removal"
                    )
                _remove_path(destination)
        except (InstallError, OSError) as recovery_exc:
            recovery_errors.append(f"new companion removal failed: {recovery_exc}")
        try:
            if destination_manifest.exists() and new_manifest:
                if (
                    new_manifest_identity is None
                    or _path_identity(destination_manifest) != new_manifest_identity
                    or _read_regular_bytes(destination_manifest) != manifest_bytes
                ):
                    raise InstallError(
                        "new manifest identity changed; refusing recovery removal"
                    )
                _remove_path(destination_manifest)
        except (InstallError, OSError) as recovery_exc:
            recovery_errors.append(f"new manifest removal failed: {recovery_exc}")
        old_destination_restored = not old_destination
        try:
            if old_destination:
                if not os.path.lexists(backup):
                    raise InstallError("old companion backup is missing")
                if os.path.lexists(destination):
                    raise InstallError(
                        "destination is occupied; old companion backup retained"
                    )
                if (
                    old_destination_identity is None
                    or _path_identity(backup) != old_destination_identity
                ):
                    raise InstallError(
                        "old companion backup identity changed; refusing restore"
                    )
                if os.name == "nt" and backup.is_dir() and not _is_reparse_point(backup):
                    renamed_identity = _rename_managed_directory(backup, destination)
                    _assert_managed_directory_rename_result(
                        backup,
                        destination,
                        renamed_identity,
                    )
                else:
                    backup.rename(destination)
                    if _path_identity(destination) != old_destination_identity:
                        raise InstallError(
                            "old companion identity changed during restore"
                        )
                old_destination_restored = True
        except (InstallError, OSError) as recovery_exc:
            recovery_errors.append(f"old companion restore failed: {recovery_exc}")
        try:
            if old_manifest:
                if not old_destination_restored:
                    raise InstallError(
                        "old companion was not restored; manifest backup retained"
                    )
                if not os.path.lexists(manifest_backup):
                    raise InstallError("old manifest backup is missing")
                if os.path.lexists(destination_manifest):
                    raise InstallError(
                        "manifest destination is occupied; old manifest backup retained"
                    )
                if (
                    old_manifest_identity is None
                    or _path_identity(manifest_backup) != old_manifest_identity
                    or old_manifest_bytes is None
                    or _read_regular_bytes(manifest_backup) != old_manifest_bytes
                ):
                    raise InstallError(
                        "old manifest backup identity changed; refusing restore"
                    )
                manifest_backup.rename(destination_manifest)
                if (
                    _path_identity(destination_manifest) != old_manifest_identity
                    or _read_regular_bytes(destination_manifest) != old_manifest_bytes
                ):
                    raise InstallError("old manifest identity changed during restore")
        except (InstallError, OSError) as recovery_exc:
            recovery_errors.append(f"old manifest restore failed: {recovery_exc}")
        if recovery_errors:
            raise InstallError(
                "Archify companion installation failed and automatic recovery was incomplete; "
                f"backup={backup} manifest_backup={manifest_backup}; "
                + "; ".join(recovery_errors)
            ) from exc
        raise
    finally:
        for path in (staging, manifest_staging):
            if path.exists() or path.is_symlink():
                try:
                    _remove_path(path)
                except OSError:
                    pass


def install_companion(
    skills_root: Path,
    source: Path = DEFAULT_SOURCE,
    manifest_path: Path = DEFAULT_MANIFEST,
    *,
    mode: str = "copy",
) -> dict[str, Any]:
    if mode not in {"link", "copy"}:
        raise InstallError(f"unsupported Archify install mode: {mode}")
    if _is_reparse_point(source):
        raise InstallError(f"Archify source snapshot must be a real directory: {source}")
    if _is_reparse_point(manifest_path):
        raise InstallError(f"Archify source manifest must be a regular file: {manifest_path}")
    source = source.resolve()
    manifest_path = manifest_path.resolve()
    if not source.is_dir() or _is_reparse_point(source):
        raise InstallError(f"Archify source snapshot is missing: {source}")
    manifest, manifest_bytes = _load_manifest_bytes(manifest_path)
    identity = verify_tree(source, manifest)

    skills_root = skills_root.expanduser().resolve()
    companion_root = skills_root / ".wuyong-third-party"
    companion_root.mkdir(parents=True, exist_ok=True)
    if (
        _is_reparse_point(companion_root)
        or companion_root.resolve().parent != skills_root
    ):
        raise InstallError("Archify companion destination escapes the skills root")
    lock_path = companion_root / ".archify-install.lock"
    try:
        descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError as exc:
        raise InstallError(f"another Archify companion installation is active: {lock_path}") from exc
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as lock_handle:
            lock_handle.write(json.dumps({"pid": os.getpid()}, sort_keys=True) + "\n")
        return _install_companion_locked(
            companion_root=companion_root,
            source=source,
            manifest=manifest,
            manifest_bytes=manifest_bytes,
            identity=identity,
            mode=mode,
        )
    finally:
        lock_path.unlink(missing_ok=True)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Install the repository-managed Archify runtime companion.")
    parser.add_argument("--skills-root", required=True)
    parser.add_argument("--source", default=str(DEFAULT_SOURCE))
    parser.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    parser.add_argument("--mode", choices=("link", "copy"), default="copy")
    parser.add_argument("--format", choices=("json", "text"), default="text")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = install_companion(
            Path(args.skills_root),
            Path(args.source),
            Path(args.manifest),
            mode=args.mode,
        )
        if args.format == "json":
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        else:
            print(
                "Archify companion ready: "
                f"{result['path']} ({result['install_kind']}, commit={result['commit']})"
            )
        return 0
    except InstallError as exc:
        if args.format == "json":
            print(json.dumps({"status": "blocked", "reason": str(exc)}, ensure_ascii=False))
        else:
            print(f"Archify companion installation blocked: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
