"""Dependency-free verification for the complete, immutable Harness2 snapshot."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import stat
import sys
from pathlib import Path, PurePosixPath
from typing import Any

SCHEMA_VERSION = "mouse-skill-harness2-snapshot/v1"
UPSTREAM_URL = "https://github.com/google-research/harness2"
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
MAX_TREE_BYTES = 1024 * 1024 * 1024
MAX_FILE_COUNT = 100_000
_SHA1 = re.compile(r"[0-9a-f]{40}\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(10)),
    *(f"LPT{i}" for i in range(10)),
}
_FORBIDDEN_PARTS = {
    ".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv",
    "codex_context", "codex_artifact", ".env", ".ssh",
}


class SnapshotError(RuntimeError):
    """The snapshot is incomplete, changed, or unsafe to use."""


def plain_path(path: Path, *, allow_missing: bool = False) -> Path:
    """Return an absolute lexical path, rejecting links and reparse ancestors."""
    result = Path(os.path.abspath(path))
    for current in reversed((result, *result.parents)):
        try:
            info = current.lstat()
        except FileNotFoundError:
            if allow_missing:
                continue
            raise SnapshotError(f"missing path: {current}") from None
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        ):
            raise SnapshotError(f"indirect path is forbidden: {current}")
    return result


def safe_relative(value: Any) -> str:
    """Validate portable Git paths before using them on Windows or POSIX."""
    if not isinstance(value, str) or not value or len(value) > 2048:
        raise SnapshotError("invalid snapshot path")
    path = PurePosixPath(value)
    if (
        path.is_absolute() or path.as_posix() != value
        or any(part in {"", ".", ".."} for part in value.split("/"))
        or any(ord(char) < 32 or char in '\\:*?"<>|' for char in value)
    ):
        raise SnapshotError(f"unsafe snapshot path: {value!r}")
    for part in path.parts:
        if (
            part.endswith((" ", "."))
            or part.split(".")[0].upper() in _RESERVED
            or part.casefold() in _FORBIDDEN_PARTS
        ):
            raise SnapshotError(f"unsupported snapshot path: {value!r}")
    return value


def git_object_hash(kind: str, raw: bytes) -> str:
    header = f"{kind} {len(raw)}\0".encode("ascii")
    return hashlib.sha1(header + raw, usedforsecurity=False).hexdigest()


def tree_hash(files: list[dict[str, Any]]) -> str:
    """Reconstruct Git tree objects from the complete manifest file list."""
    root: dict[str, Any] = {}
    for row in files:
        parts = safe_relative(row["path"]).split("/")
        node = root
        for part in parts[:-1]:
            existing = node.setdefault(part, {})
            if not isinstance(existing, dict):
                raise SnapshotError(f"file/directory collision: {row['path']}")
            node = existing
        if parts[-1] in node:
            raise SnapshotError(f"duplicate file or directory: {row['path']}")
        node[parts[-1]] = (row["mode"], row["git_blob"])

    def digest(node: dict[str, Any]) -> str:
        entries: list[tuple[bytes, bytes]] = []
        for name, child in node.items():
            is_directory = isinstance(child, dict)
            mode, identity = ("40000", digest(child)) if is_directory else child
            encoded = name.encode("utf-8")
            entry = mode.encode("ascii") + b" " + encoded + b"\0" + bytes.fromhex(identity)
            entries.append((encoded + (b"/" if is_directory else b""), entry))
        return git_object_hash("tree", b"".join(item[1] for item in sorted(entries)))

    return digest(root)


def _object_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise SnapshotError(f"duplicate JSON property: {key}")
        result[key] = value
    return result


def validate_manifest(manifest: dict[str, Any]) -> tuple[list[dict[str, Any]], set[str]]:
    """Validate the manifest structure and its Git commit/tree binding."""
    if (
        not isinstance(manifest, dict)
        or manifest.get("schema_version") != SCHEMA_VERSION
        or manifest.get("project") != "harness2"
    ):
        raise SnapshotError("unsupported Harness2 snapshot manifest")
    upstream = manifest.get("upstream", {})
    snapshot = manifest.get("snapshot", {})
    if not isinstance(upstream, dict) or not isinstance(snapshot, dict):
        raise SnapshotError("missing snapshot or upstream metadata")
    if upstream.get("url") != UPSTREAM_URL or upstream.get("repository") != "google-research/harness2":
        raise SnapshotError("unexpected Harness2 upstream identity")
    for key in ("commit", "tree"):
        if not isinstance(upstream.get(key), str) or not _SHA1.fullmatch(upstream[key]):
            raise SnapshotError(f"invalid Git {key} identity")
    try:
        raw_commit = base64.b64decode(upstream["commit_object_base64"], validate=True)
    except (KeyError, ValueError, TypeError) as exc:
        raise SnapshotError("invalid Git commit object") from exc
    if (
        len(raw_commit) > 1024 * 1024
        or git_object_hash("commit", raw_commit) != upstream["commit"]
        or not raw_commit.startswith(f"tree {upstream['tree']}\n".encode("ascii"))
    ):
        raise SnapshotError("Git commit object identity or tree binding mismatch")
    files = snapshot.get("files")
    if not isinstance(files, list) or not 0 < len(files) <= MAX_FILE_COUNT:
        raise SnapshotError("invalid snapshot file list")
    names: set[str] = set()
    portable_names: dict[str, str] = {}
    directories: set[str] = set()
    total_bytes = 0
    for row in files:
        if not isinstance(row, dict):
            raise SnapshotError("invalid snapshot file entry")
        name = safe_relative(row.get("path"))
        if name in names:
            raise SnapshotError(f"duplicate snapshot file: {name}")
        names.add(name)
        parts = name.split("/")
        for index in range(1, len(parts) + 1):
            prefix = "/".join(parts[:index])
            old = portable_names.setdefault(prefix.casefold(), prefix)
            if old != prefix:
                raise SnapshotError(f"case-colliding snapshot path: {name}")
            if index < len(parts):
                directories.add(prefix)
        if row.get("mode") not in {"100644", "100755"}:
            raise SnapshotError(f"unsupported Git mode: {name}")
        if type(row.get("bytes")) is not int or not 0 <= row["bytes"] <= MAX_TREE_BYTES:
            raise SnapshotError(f"invalid file size: {name}")
        for field, pattern in (("git_blob", _SHA1), ("sha256", _SHA256)):
            if not isinstance(row.get(field), str) or not pattern.fullmatch(row[field]):
                raise SnapshotError(f"invalid {field}: {name}")
        total_bytes += row["bytes"]
    if names & directories:
        raise SnapshotError("snapshot contains a file/directory collision")
    if (
        total_bytes > MAX_TREE_BYTES
        or snapshot.get("file_count") != len(files)
        or snapshot.get("directory_count") != len(directories)
        or snapshot.get("total_bytes") != total_bytes
    ):
        raise SnapshotError("snapshot count or size mismatch")
    if tree_hash(files) != upstream["tree"]:
        raise SnapshotError("complete file list does not match the upstream Git tree")
    return files, directories


def _parse_mountinfo(text: str) -> list[dict[str, Any]]:
    """Read Linux mount identity; 9p alone does not identify a Windows mount."""
    mounts: list[dict[str, Any]] = []
    escapes = {"040": " ", "011": "\t", "012": "\n", "134": "\\"}
    for line in text.splitlines():
        before, separator, after = line.partition(" - ")
        left, right = before.split(), after.split()
        if not separator or len(left) < 6 or len(right) < 3:
            continue
        try:
            mount_id = int(left[0])
        except ValueError:
            continue
        point = re.sub(r"\\(040|011|012|134)", lambda match: escapes[match[1]], left[4])
        if not point.startswith("/"):
            continue
        options = set(re.split(r"[,;]", left[5] + "," + right[2]))
        mounts.append({
            "mount_id": mount_id,
            "mount_point": point,
            "filesystem": right[0],
            "windows_projection": right[0] == "drvfs" or (
                right[0] == "9p" and "aname=drvfs" in options
            ),
            "posix_metadata": any(option.split("=", 1)[0] == "metadata" for option in options),
        })
    return mounts


def _mode_mounts() -> list[dict[str, Any]]:
    if sys.platform != "linux":
        return []
    try:
        with Path("/proc/self/mountinfo").open("r", encoding="utf-8") as stream:
            text = stream.read(1024 * 1024 + 1)
        if len(text) > 1024 * 1024:
            return []
        return _parse_mountinfo(text)
    except (OSError, UnicodeError):
        # Missing host evidence never grants an exemption from POSIX checking.
        return []


def _mode_exemption(path: Path, mounts: list[dict[str, Any]], *,
                    windows_host: bool | None = None) -> dict[str, str] | None:
    is_windows_host = windows_host if windows_host is not None else os.name == "nt"
    if is_windows_host:
        return {
            "reason": "windows-host-does-not-expose-posix-executable-bits",
            "mount_point": path.anchor,
            "filesystem": "windows",
        }
    portable_path = PurePosixPath(path.as_posix())
    candidates = [
        mount for mount in mounts
        if portable_path == PurePosixPath(mount["mount_point"])
        or PurePosixPath(mount["mount_point"]) in portable_path.parents
    ]
    if not candidates:
        return None
    mount = max(candidates, key=lambda item: (len(item["mount_point"]), item["mount_id"]))
    if mount["windows_projection"] and not mount["posix_metadata"]:
        return {
            "reason": "windows-mount-without-posix-metadata",
            "mount_point": mount["mount_point"],
            "filesystem": mount["filesystem"],
        }
    return None


def _verify(root: Path, manifest_path: Path, coverage: dict[str, Any] | None) -> dict[str, Any]:
    root = plain_path(root)
    manifest_path = plain_path(manifest_path)
    if not root.is_dir() or not stat.S_ISREG(manifest_path.stat().st_mode):
        raise SnapshotError("snapshot root or manifest has the wrong type")
    with manifest_path.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST_BYTES + 1)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise SnapshotError("snapshot manifest exceeds the size limit")
    manifest = json.loads(raw.decode("utf-8"), object_pairs_hook=_object_pairs)
    files, directories = validate_manifest(manifest)
    expected = {row["path"]: row for row in files}
    mounts = _mode_mounts()
    checked_modes = 0
    exemptions: dict[tuple[str, str, str], dict[str, Any]] = {}
    observed_files: set[str] = set()
    observed_directories: set[str] = set()
    pending = [root]
    while pending:
        directory = pending.pop()
        for path in directory.iterdir():
            plain_path(path)
            name = path.relative_to(root).as_posix()
            info = path.lstat()
            if stat.S_ISDIR(info.st_mode):
                if name not in directories:
                    raise SnapshotError(f"unexpected snapshot directory: {name}")
                observed_directories.add(name)
                pending.append(path)
            elif stat.S_ISREG(info.st_mode):
                row = expected.get(name)
                if row is None:
                    raise SnapshotError(f"unexpected snapshot file: {name}")
                exemption = _mode_exemption(path, mounts)
                if exemption is None:
                    if bool(info.st_mode & 0o111) != (row["mode"] == "100755"):
                        raise SnapshotError(f"snapshot executable mode mismatch: {name}")
                    checked_modes += 1
                else:
                    key = (exemption["reason"], exemption["mount_point"], exemption["filesystem"])
                    observation = exemptions.setdefault(key, {**exemption, "file_count": 0})
                    observation["file_count"] += 1
                sha256 = hashlib.sha256()
                blob = hashlib.sha1(usedforsecurity=False)
                blob.update(f"blob {row['bytes']}\0".encode("ascii"))
                size = 0
                with path.open("rb") as stream:
                    while chunk := stream.read(min(1024 * 1024, row["bytes"] - size + 1)):
                        size += len(chunk)
                        if size > row["bytes"]:
                            raise SnapshotError(f"snapshot file size mismatch: {name}")
                        sha256.update(chunk)
                        blob.update(chunk)
                if size != row["bytes"] or sha256.hexdigest() != row["sha256"] or blob.hexdigest() != row["git_blob"]:
                    raise SnapshotError(f"snapshot content identity mismatch: {name}")
                observed_files.add(name)
            else:
                raise SnapshotError(f"special snapshot object is forbidden: {name}")
    if observed_files != set(expected) or observed_directories != directories:
        raise SnapshotError("snapshot is missing expected files or directories")
    if coverage is not None:
        skipped_modes = len(files) - checked_modes
        coverage.clear()
        coverage.update({
            "content": "verified",
            "git_tree_and_mode_metadata": "verified",
            "filesystem_executable_bits": {
                "status": "verified" if not skipped_modes else "partial" if checked_modes else "unverified",
                "verified_file_count": checked_modes,
                "unverified_file_count": skipped_modes,
                "exceptions": [exemptions[key] for key in sorted(exemptions)],
            },
        })
    return manifest


def verify(root: Path, manifest_path: Path, *,
           coverage: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return the unchanged manifest after content and Git identity verification.

    POSIX executable bits are checked on native filesystems. Windows hosts and
    explicitly identified Linux drvfs/9p Windows mounts without metadata cannot
    supply that evidence; their manifest modes remain bound to the Git tree.
    When supplied, ``coverage`` is populated only after successful verification,
    distinguishing actual filesystem-mode checks from these platform limits.
    """
    try:
        if coverage is not None and not isinstance(coverage, dict):
            raise SnapshotError("verification coverage output must be a dictionary")
        return _verify(Path(root), Path(manifest_path), coverage)
    except SnapshotError:
        raise
    except (OSError, ValueError, TypeError, KeyError, UnicodeError) as exc:
        raise SnapshotError(f"snapshot verification failed: {exc}") from exc
