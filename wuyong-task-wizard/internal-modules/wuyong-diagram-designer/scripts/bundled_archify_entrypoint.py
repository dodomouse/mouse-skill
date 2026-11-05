#!/usr/bin/env python3
"""Resolve the repository-managed Archify snapshot, then run the stable facade."""

from __future__ import annotations

import hashlib
import json
import os
import runpy
import re
import stat
import sys
from pathlib import Path, PurePosixPath
from typing import Any, Mapping, Sequence


SCRIPT_DIR = Path(__file__).resolve().parent
MODULE_ROOT = SCRIPT_DIR.parent
WIZARD_ROOT = MODULE_ROOT.parents[1]
POINTER_PATH = MODULE_ROOT / "templates" / "archify-runtime-link.json"
FACADE_PATH = SCRIPT_DIR / "diagram_capability.py"
POINTER_SCHEMA = "mouse-skill-archify-runtime-link/v1"
SNAPSHOT_SCHEMA = "mouse-skill-third-project-snapshot/v1"
EXPLICIT_FLAGS = ("--archify-bin", "--archify-root")
SUPPORTED_VERSION = ">=2.15.0,<3.0.2 || =3.1.0 || =3.2.0"
SUPPORTED_PACKAGE_BIN = "./bin/archify.mjs"
ALLOWED_FILE_MODES = {"100644", "100755"}
MAX_FILE_COUNT = 100_000
MAX_TREE_BYTES = 1024 * 1024 * 1024
MAX_TREE_ENTRIES = MAX_FILE_COUNT * 2
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


class BundledArchifyError(RuntimeError):
    """The bundled runtime link is invalid."""


def _load_json(path: Path) -> dict[str, Any]:
    try:
        if _is_reparse_point(path) or not path.is_file():
            raise BundledArchifyError(f"JSON must be a regular file: {path}")
        if path.stat().st_size > MAX_MANIFEST_BYTES:
            raise BundledArchifyError(f"JSON exceeds the configured size limit: {path}")
        with path.open("rb") as handle:
            raw = handle.read(MAX_MANIFEST_BYTES + 1)
        if len(raw) > MAX_MANIFEST_BYTES:
            raise BundledArchifyError(f"JSON exceeds the configured size limit: {path}")
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise BundledArchifyError(f"JSON could not be read: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise BundledArchifyError(f"JSON must be an object: {path}")
    return payload


def _git_blob_sha1(path: Path, expected_size: int | None = None) -> tuple[str, int]:
    digest = hashlib.sha1(usedforsecurity=False)
    bytes_read = 0
    with path.open("rb") as handle:
        # Match the readable Git blob, including on transparent Windows storage.
        size = handle.seek(0, os.SEEK_END)
        handle.seek(0)
        if expected_size is not None and size != expected_size:
            raise BundledArchifyError(f"bundled Archify file size changed before hashing: {path}")
        digest.update(f"blob {size}\0".encode("ascii"))
        while True:
            limit = 1024 * 1024
            if expected_size is not None:
                limit = min(limit, expected_size - bytes_read + 1)
            chunk = handle.read(limit)
            if not chunk:
                break
            bytes_read += len(chunk)
            if expected_size is not None and bytes_read > expected_size:
                raise BundledArchifyError(f"bundled Archify file grew while hashing: {path}")
            digest.update(chunk)
    if bytes_read != size:
        raise BundledArchifyError(f"bundled Archify file changed while hashing: {path}")
    return digest.hexdigest(), size


def _scan_regular_files(root: Path) -> set[str]:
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
                        raise BundledArchifyError("bundled Archify tree contains too many entries")
                    relative = prefix / entry.name
                    info = entry.stat(follow_symlinks=False)
                    attributes = getattr(info, "st_file_attributes", 0)
                    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                    if entry.is_symlink() or bool(attributes & reparse_flag):
                        raise BundledArchifyError(
                            f"bundled Archify contains a link or junction: {relative.as_posix()}"
                        )
                    if stat.S_ISDIR(info.st_mode):
                        pending.append((Path(entry.path), relative))
                    elif stat.S_ISREG(info.st_mode):
                        files.add(relative.as_posix())
                        total_bytes += info.st_size
                        if len(files) > MAX_FILE_COUNT or total_bytes > MAX_TREE_BYTES:
                            raise BundledArchifyError(
                                "bundled Archify tree exceeds the configured limits"
                            )
                    else:
                        raise BundledArchifyError(
                            f"bundled Archify contains a special entry: {relative.as_posix()}"
                        )
        except OSError as exc:
            raise BundledArchifyError(f"bundled Archify directory could not be scanned: {exc}") from exc
    return files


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


def _version_tuple(value: object) -> tuple[int, int, int]:
    match = re.fullmatch(
        r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})",
        str(value or ""),
    )
    if match is None:
        raise BundledArchifyError("bundled Archify package version is invalid")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def explicit_configuration_present(
    argv: Sequence[str],
    environment: Mapping[str, str],
) -> bool:
    for item in argv:
        if any(item == flag or item.startswith(f"{flag}=") for flag in EXPLICIT_FLAGS):
            return True
    return any(environment.get(name) for name in ("ARCHIFY_BIN", "ARCHIFY_ROOT"))


def _safe_relative(value: object, field: str) -> PurePosixPath:
    text = str(value or "")
    path = PurePosixPath(text)
    if (
        not text
        or "\\" in text
        or path.is_absolute()
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise BundledArchifyError(f"{field} must be a safe relative path")
    for part in path.parts:
        if any(ord(character) < 32 or character in '<>:"|?*' for character in part):
            raise BundledArchifyError(f"{field} must be portable to Windows")
        if part.endswith((" ", ".")):
            raise BundledArchifyError(f"{field} must be portable to Windows")
        if part.split(".", 1)[0].rstrip(" ").upper() in WINDOWS_RESERVED_NAMES:
            raise BundledArchifyError(f"{field} uses a reserved Windows name")
    return path


def _manifest_file_map(manifest: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    snapshot = manifest.get("snapshot") if isinstance(manifest.get("snapshot"), dict) else {}
    files = snapshot.get("files")
    if not isinstance(files, list):
        raise BundledArchifyError("Archify snapshot manifest is missing its file identities")
    result: dict[str, Mapping[str, Any]] = {}
    portable_names: dict[str, str] = {}
    portable_components: dict[str, str] = {}
    total_bytes = 0
    for item in files:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str):
            raise BundledArchifyError("Archify snapshot manifest contains an invalid file identity")
        relative = _safe_relative(item["path"], "snapshot.files.path").as_posix()
        portable = relative.casefold()
        digest = item.get("sha1")
        size = item.get("bytes")
        if relative in result or portable in portable_names:
            raise BundledArchifyError("Archify snapshot manifest contains duplicate file paths")
        prefix = PurePosixPath()
        for part in PurePosixPath(relative).parts:
            prefix /= part
            portable_prefix = prefix.as_posix().casefold()
            prior = portable_components.get(portable_prefix)
            if prior is not None and prior != prefix.as_posix():
                raise BundledArchifyError("Archify snapshot manifest contains case-conflicting paths")
            portable_components[portable_prefix] = prefix.as_posix()
        if item.get("mode") not in ALLOWED_FILE_MODES:
            raise BundledArchifyError("Archify snapshot manifest contains an invalid file mode")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{40}", digest):
            raise BundledArchifyError("Archify snapshot manifest contains an invalid file hash")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise BundledArchifyError("Archify snapshot manifest contains an invalid file size")
        result[relative] = item
        portable_names[portable] = relative
        total_bytes += size
        if len(result) > MAX_FILE_COUNT or total_bytes > MAX_TREE_BYTES:
            raise BundledArchifyError("Archify snapshot exceeds the configured limits")
    return result


def _verify_key_file(root: Path, files: Mapping[str, Mapping[str, Any]], relative: str) -> None:
    item = files.get(relative)
    path = root.joinpath(*PurePosixPath(relative).parts)
    if item is None or not path.is_file() or path.is_symlink():
        raise BundledArchifyError(f"bundled Archify key file is missing: {relative}")
    digest, size = _git_blob_sha1(path, int(item["bytes"]))
    if digest != item.get("sha1") or size != item.get("bytes"):
        raise BundledArchifyError(f"bundled Archify key file identity differs: {relative}")


def validate_candidate(root: Path, manifest_path: Path, pointer: Mapping[str, Any]) -> Path:
    manifest = _load_json(manifest_path)
    upstream = manifest.get("upstream") if isinstance(manifest.get("upstream"), dict) else {}
    package_record = manifest.get("package") if isinstance(manifest.get("package"), dict) else {}
    if (
        manifest.get("schema_version") != SNAPSHOT_SCHEMA
        or manifest.get("project") != "archify"
        or upstream.get("repository") != pointer.get("required_upstream")
        or not isinstance(upstream.get("commit"), str)
        or not re.fullmatch(r"[0-9a-f]{40}", upstream["commit"])
        or not isinstance(upstream.get("tree"), str)
        or not re.fullmatch(r"[0-9a-f]{40}", upstream["tree"])
        or pointer.get("supported_version") != SUPPORTED_VERSION
    ):
        raise BundledArchifyError("bundled Archify provenance does not match the runtime link")
    package_subdirectory = _safe_relative(pointer.get("package_subdirectory"), "package_subdirectory")
    expected_package_path = (package_subdirectory / "package.json").as_posix()
    if (
        package_record.get("path") != expected_package_path
        or package_record.get("name") != "archify"
    ):
        raise BundledArchifyError("bundled Archify package record is invalid")
    package_root = root.joinpath(*package_subdirectory.parts)
    package_path = package_root / "package.json"
    package = _load_json(package_path)
    bin_value = package.get("bin") if isinstance(package.get("bin"), dict) else {}
    bin_entry = bin_value.get("archify")
    if (
        package.get("name") != "archify"
        or package.get("version") != package_record.get("version")
        or bin_entry != package_record.get("bin")
        or bin_entry != SUPPORTED_PACKAGE_BIN
        or not isinstance(bin_entry, str)
    ):
        raise BundledArchifyError("bundled Archify package metadata differs from provenance")
    version = _version_tuple(package.get("version"))
    if not ((2, 15, 0) <= version < (3, 0, 2) or version in {(3, 1, 0), (3, 2, 0)}):
        raise BundledArchifyError("bundled Archify package version is outside the supported range")
    bin_relative = _safe_relative(bin_entry, "package.bin.archify")
    bin_path = package_root.joinpath(*bin_relative.parts).resolve()
    try:
        bin_path.relative_to(package_root.resolve())
    except ValueError as exc:
        raise BundledArchifyError("bundled Archify command entry escapes its package") from exc
    files = _manifest_file_map(manifest)
    actual = _scan_regular_files(root)
    if actual != set(files):
        missing = sorted(set(files) - actual)
        extra = sorted(actual - set(files))
        raise BundledArchifyError(
            f"bundled Archify file set differs: missing={missing[:3]!r} extra={extra[:3]!r}"
        )
    total_bytes = 0
    for relative, item in files.items():
        _verify_key_file(root, files, relative)
        total_bytes += int(item.get("bytes", -1))
    expected_bin = (package_subdirectory / bin_relative).as_posix()
    if expected_bin not in files or not bin_path.is_file():
        raise BundledArchifyError("bundled Archify command entry is not part of the snapshot")
    snapshot = manifest.get("snapshot") if isinstance(manifest.get("snapshot"), dict) else {}
    file_count = snapshot.get("file_count")
    expected_total_bytes = snapshot.get("total_bytes")
    if (
        isinstance(file_count, bool)
        or not isinstance(file_count, int)
        or file_count < 0
        or isinstance(expected_total_bytes, bool)
        or not isinstance(expected_total_bytes, int)
        or expected_total_bytes < 0
        or len(files) != file_count
        or total_bytes != expected_total_bytes
    ):
        raise BundledArchifyError("bundled Archify aggregate file counts differ")
    return package_root


def resolve_bundled_archify_root(pointer_path: Path = POINTER_PATH) -> Path | None:
    pointer = _load_json(pointer_path)
    if (
        pointer.get("schema_version") != POINTER_SCHEMA
        or pointer.get("resolution_base") != "wizard_parent"
    ):
        raise BundledArchifyError("Archify runtime link schema or base is unsupported")
    candidates = pointer.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise BundledArchifyError("Archify runtime link has no candidates")
    base = WIZARD_ROOT.parent.resolve()
    errors: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            errors.append("candidate is not an object")
            continue
        try:
            relative_root = _safe_relative(candidate.get("path"), "candidate.path")
            relative_manifest = _safe_relative(candidate.get("manifest"), "candidate.manifest")
            unresolved_root = base.joinpath(*relative_root.parts)
            manifest_path = base.joinpath(*relative_manifest.parts)
            unresolved_root.relative_to(base)
            manifest_path.relative_to(base)
            kind = str(candidate.get("kind") or "")
            if kind not in {"repository_snapshot", "installed_companion"}:
                raise BundledArchifyError(f"unsupported Archify runtime candidate kind: {kind}")
        except (BundledArchifyError, OSError, ValueError) as exc:
            errors.append(f"{candidate.get('kind', 'candidate')}: {exc}")
            continue
        try:
            root_present = unresolved_root.exists() or _is_reparse_point(unresolved_root)
            manifest_present = manifest_path.exists() or _is_reparse_point(manifest_path)
        except OSError as exc:
            raise BundledArchifyError(
                f"{kind} candidate presence could not be checked: {exc}"
            ) from exc
        if root_present != manifest_present:
            missing = "snapshot directory" if not root_present else "manifest"
            raise BundledArchifyError(f"{kind} candidate is incomplete: {missing} is missing")
        if not root_present:
            continue
        try:
            if not unresolved_root.is_dir():
                raise BundledArchifyError("candidate snapshot must be a directory")
            if _is_reparse_point(manifest_path) or not manifest_path.is_file():
                raise BundledArchifyError("candidate manifest must be a regular file")
            manifest_path.resolve().relative_to(base)
            if kind == "repository_snapshot" and _is_reparse_point(unresolved_root):
                raise BundledArchifyError("repository snapshot must not be a link or junction")
            if kind == "repository_snapshot":
                unresolved_root.resolve().relative_to(base)
            return validate_candidate(unresolved_root.resolve(), manifest_path, pointer)
        except (BundledArchifyError, OSError, ValueError) as exc:
            errors.append(f"{candidate.get('kind', 'candidate')}: {exc}")
    if errors:
        raise BundledArchifyError("; ".join(errors))
    return None


def main(argv: list[str] | None = None) -> int:
    effective_argv = list(sys.argv[1:] if argv is None else argv)
    if not explicit_configuration_present(effective_argv, os.environ):
        try:
            bundled_root = resolve_bundled_archify_root()
        except BundledArchifyError as exc:
            print(f"bundled Archify runtime link is invalid: {exc}", file=sys.stderr)
            return 2
        if bundled_root is not None:
            os.environ["ARCHIFY_ROOT"] = str(bundled_root)
    if not FACADE_PATH.is_file():
        print(f"diagram facade is missing: {FACADE_PATH}", file=sys.stderr)
        return 2
    original_argv = sys.argv
    try:
        sys.argv = [str(FACADE_PATH), *effective_argv]
        runpy.run_path(str(FACADE_PATH), run_name="__main__")
    except SystemExit as exc:
        if exc.code is None:
            return 0
        if isinstance(exc.code, int):
            return exc.code
        print(str(exc.code), file=sys.stderr)
        return 1
    finally:
        sys.argv = original_argv
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
