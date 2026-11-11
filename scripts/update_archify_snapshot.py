#!/usr/bin/env python3
"""Synchronize the complete Archify upstream tree without creating Git refs.

The updater uses GitHub's commit archive with either the tree API or read-only
local Git objects. The extracted working tree is kept byte-for-byte verifiable
by the Git blob identities recorded in ``3rd-project/archify.upstream.json``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import uuid
from pathlib import Path, PurePosixPath
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent.parent
THIRD_PROJECT_ROOT = ROOT / "3rd-project"
SNAPSHOT_ROOT = THIRD_PROJECT_ROOT / "archify"
MANIFEST_PATH = THIRD_PROJECT_ROOT / "archify.upstream.json"
UPSTREAM_REPOSITORY = "tt-a1i/archify"
UPSTREAM_URL = f"https://github.com/{UPSTREAM_REPOSITORY}"
API_ROOT = f"https://api.github.com/repos/{UPSTREAM_REPOSITORY}"
SCHEMA_VERSION = "mouse-skill-third-project-snapshot/v1"
USER_AGENT = "mouse-skill-archify-snapshot/1"
ALLOWED_FILE_MODES = {"100644", "100755"}
MAX_FILE_COUNT = 100_000
MAX_TREE_BYTES = 1024 * 1024 * 1024
MAX_TREE_ENTRIES = MAX_FILE_COUNT * 2
MAX_ARCHIVE_BYTES = 512 * 1024 * 1024
MAX_MANIFEST_BYTES = 16 * 1024 * 1024
SUPPORTED_PACKAGE_BIN = "./bin/archify.mjs"
SUPPORTED_STABLE_VERSIONS = {(3, 0, 1), (3, 1, 0), (3, 2, 0)}
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{number}" for number in range(1, 10)),
    *(f"LPT{number}" for number in range(1, 10)),
}


class SnapshotError(RuntimeError):
    """A deterministic snapshot or provenance check failed."""


def _request(url: str, *, accept: str) -> Any:
    request = Request(
        url,
        headers={"Accept": accept, "User-Agent": USER_AGENT},
        method="GET",
    )
    try:
        return urlopen(request, timeout=60)
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise SnapshotError(f"upstream request failed: {url}: {exc}") from exc


def _request_json(url: str) -> dict[str, Any]:
    with _request(url, accept="application/vnd.github+json") as response:
        try:
            payload = json.load(response)
        except (UnicodeError, ValueError) as exc:
            raise SnapshotError(f"upstream response is not valid JSON: {url}") from exc
    if not isinstance(payload, dict):
        raise SnapshotError(f"upstream response must be a JSON object: {url}")
    return payload


def _load_bounded_json_object(path: Path, label: str) -> dict[str, Any]:
    if _is_reparse_point(path) or not path.is_file():
        raise SnapshotError(f"{label} must be a regular file: {path}")
    try:
        with path.open("rb") as handle:
            raw = handle.read(MAX_MANIFEST_BYTES + 1)
        if len(raw) > MAX_MANIFEST_BYTES:
            raise SnapshotError(f"{label} exceeds the configured size limit")
        payload = json.loads(raw.decode("utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        raise SnapshotError(f"{label} could not be read: {path}: {exc}") from exc
    if not isinstance(payload, dict):
        raise SnapshotError(f"{label} must be a JSON object")
    return payload


def _git_blob_sha1(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data, usedforsecurity=False).hexdigest()


def _git_blob_sha1_file(path: Path, expected_size: int | None = None) -> tuple[str, int]:
    digest = hashlib.sha1(usedforsecurity=False)
    bytes_read = 0
    with path.open("rb") as handle:
        # Protected Windows files can report their encrypted storage size via
        # stat(), while this stream exposes the original Git blob bytes.
        size = handle.seek(0, os.SEEK_END)
        handle.seek(0)
        if expected_size is not None and size != expected_size:
            raise SnapshotError(f"snapshot file size changed before hashing: {path}")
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
                raise SnapshotError(f"snapshot file grew while hashing: {path}")
            digest.update(chunk)
    if bytes_read != size:
        raise SnapshotError(f"snapshot file changed while hashing: {path}")
    return digest.hexdigest(), size


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_reparse_point(path: Path) -> bool:
    """Return true for links and Windows junction/reparse objects."""
    try:
        if path.is_symlink():
            return True
        is_junction = getattr(path, "is_junction", None)
        if callable(is_junction) and is_junction():
            return True
        attributes = getattr(path.lstat(), "st_file_attributes", 0)
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        return bool(attributes & reparse_flag)
    except FileNotFoundError:
        return False


def _safe_relative_path(value: str) -> PurePosixPath:
    if not value or "\\" in value or "\x00" in value:
        raise SnapshotError(f"unsafe archive path: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise SnapshotError(f"unsafe archive path: {value!r}")
    for part in path.parts:
        if any(ord(character) < 32 or character in '<>:"|?*' for character in part):
            raise SnapshotError(f"path is not portable to Windows: {value!r}")
        if part.endswith((" ", ".")):
            raise SnapshotError(f"path is not portable to Windows: {value!r}")
        if part.split(".", 1)[0].rstrip(" ").upper() in WINDOWS_RESERVED_NAMES:
            raise SnapshotError(f"path uses a reserved Windows name: {value!r}")
    return path


def _version_tuple(value: object) -> tuple[int, int, int]:
    match = re.fullmatch(
        r"(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})\.(0|[1-9][0-9]{0,8})",
        str(value or ""),
    )
    if match is None:
        raise SnapshotError("Archify package version is invalid")
    return tuple(int(part) for part in match.groups())  # type: ignore[return-value]


def _validated_file_map(files: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    expected: dict[str, dict[str, Any]] = {}
    portable_names: dict[str, str] = {}
    portable_components: dict[str, str] = {}
    total_bytes = 0
    for item in files:
        if not isinstance(item, dict):
            raise SnapshotError("snapshot file identity must be an object")
        if not isinstance(item.get("path"), str):
            raise SnapshotError("snapshot file path must be a string")
        relative = _safe_relative_path(item["path"]).as_posix()
        portable = relative.casefold()
        if relative in expected or portable in portable_names:
            raise SnapshotError(
                f"snapshot contains a duplicate or case-conflicting path: {relative}"
            )
        prefix = PurePosixPath()
        for part in PurePosixPath(relative).parts:
            prefix /= part
            portable_prefix = prefix.as_posix().casefold()
            prior = portable_components.get(portable_prefix)
            if prior is not None and prior != prefix.as_posix():
                raise SnapshotError(f"snapshot contains a case-conflicting path: {relative}")
            portable_components[portable_prefix] = prefix.as_posix()
        mode = item.get("mode")
        digest = item.get("sha1")
        size = item.get("bytes")
        if mode not in ALLOWED_FILE_MODES:
            raise SnapshotError(f"snapshot file mode is unsupported: {relative}")
        if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{40}", digest) is None:
            raise SnapshotError(f"snapshot file identity is invalid: {relative}")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise SnapshotError(f"snapshot file size is invalid: {relative}")
        expected[relative] = item
        portable_names[portable] = relative
        total_bytes += size
        if len(expected) > MAX_FILE_COUNT or total_bytes > MAX_TREE_BYTES:
            raise SnapshotError("snapshot exceeds the configured file or byte limit")
    return expected


def _resolve_upstream(ref: str) -> dict[str, Any]:
    commit = _request_json(f"{API_ROOT}/commits/{quote(ref, safe='')}")
    sha = commit.get("sha")
    commit_data = commit.get("commit") if isinstance(commit.get("commit"), dict) else {}
    tree_data = commit_data.get("tree") if isinstance(commit_data.get("tree"), dict) else {}
    tree_sha = tree_data.get("sha")
    if (
        not isinstance(sha, str)
        or re.fullmatch(r"[0-9a-f]{40}", sha) is None
        or not isinstance(tree_sha, str)
        or re.fullmatch(r"[0-9a-f]{40}", tree_sha) is None
    ):
        raise SnapshotError("upstream commit response omitted a full commit or tree identity")

    tree = _request_json(f"{API_ROOT}/git/trees/{tree_sha}?recursive=1")
    if tree.get("truncated") is not False:
        raise SnapshotError("upstream recursive tree is truncated")
    raw_entries = tree.get("tree")
    if not isinstance(raw_entries, list):
        raise SnapshotError("upstream recursive tree is missing entries")

    files: list[dict[str, Any]] = []
    tree_paths: dict[str, str] = {}
    directories = 0
    for raw in raw_entries:
        if not isinstance(raw, dict):
            raise SnapshotError("upstream tree contains a non-object entry")
        if not isinstance(raw.get("path"), str):
            raise SnapshotError("upstream tree path must be a string")
        path = _safe_relative_path(raw["path"]).as_posix()
        portable_path = path.casefold()
        if portable_path in tree_paths:
            raise SnapshotError(f"upstream tree has a case-conflicting path: {path}")
        tree_paths[portable_path] = path
        if len(tree_paths) > MAX_TREE_ENTRIES:
            raise SnapshotError("upstream tree contains too many entries")
        entry_type = raw.get("type")
        mode = raw.get("mode")
        if not isinstance(entry_type, str) or not isinstance(mode, str):
            raise SnapshotError(f"upstream tree entry type or mode is invalid: {path}")
        if entry_type == "tree" and mode == "040000":
            directories += 1
            continue
        if entry_type != "blob" or mode not in ALLOWED_FILE_MODES:
            raise SnapshotError(
                f"unsupported upstream tree entry: path={path!r} type={entry_type!r} mode={mode!r}"
            )
        blob_sha = raw.get("sha")
        size = raw.get("size")
        if (
            not isinstance(blob_sha, str)
            or re.fullmatch(r"[0-9a-f]{40}", blob_sha) is None
            or isinstance(size, bool)
            or not isinstance(size, int)
            or size < 0
        ):
            raise SnapshotError(f"invalid upstream blob metadata: {path}")
        files.append({"path": path, "mode": mode, "sha1": blob_sha, "bytes": size})

    files.sort(key=lambda item: item["path"])
    _validated_file_map(files)
    author = commit_data.get("author") if isinstance(commit_data.get("author"), dict) else {}
    committer = commit_data.get("committer") if isinstance(commit_data.get("committer"), dict) else {}
    verification = (
        commit_data.get("verification")
        if isinstance(commit_data.get("verification"), dict)
        else {}
    )
    return {
        "ref": ref,
        "commit": sha,
        "tree": tree_sha,
        "commit_date": str(committer.get("date") or author.get("date") or ""),
        "commit_message": str(commit_data.get("message") or "").splitlines()[0],
        "commit_verified": verification.get("verified") is True,
        "directory_count": directories,
        "files": files,
    }


def _download_archive(commit: str, destination: Path) -> str:
    url = f"https://codeload.github.com/{UPSTREAM_REPOSITORY}/tar.gz/{commit}"
    digest = hashlib.sha256()
    with _request(url, accept="application/octet-stream") as response, destination.open("wb") as output:
        downloaded = 0
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            downloaded += len(chunk)
            if downloaded > MAX_ARCHIVE_BYTES:
                raise SnapshotError("upstream archive exceeds the configured download limit")
            digest.update(chunk)
            output.write(chunk)
    if destination.stat().st_size <= 0:
        raise SnapshotError("downloaded upstream archive is empty")
    return digest.hexdigest()


def _resolve_upstream_git(ref: str, source_git: Path) -> dict[str, Any]:
    """Read committed objects without checkout, ref creation or working-tree writes.

    The subsequent sync still fetches the official commit archive and verifies
    every blob, so a local object store cannot substitute an unlisted archive.
    Local signatures are not asserted to have GitHub's verified status.
    """
    try:
        source_git = source_git.expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise SnapshotError(f"local Git object store is unavailable: {exc}") from exc

    def git(*args: str) -> bytes:
        try:
            completed = subprocess.run(
                ["git", "--no-replace-objects", "-C", str(source_git), *args],
                check=False, capture_output=True, timeout=60,
                env={**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"},
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise SnapshotError(f"local Git object read failed: {exc}") from exc
        if completed.returncode:
            raise SnapshotError(
                "local Git object read failed: "
                + completed.stderr.decode("utf-8", errors="replace").strip()
            )
        return completed.stdout

    commit = git("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").decode("ascii").strip()
    tree = git("rev-parse", "--verify", "--end-of-options", f"{commit}^{{tree}}").decode("ascii").strip()
    if not all(re.fullmatch(r"[0-9a-f]{40}", value) for value in (commit, tree)):
        raise SnapshotError("local Git did not resolve full commit and tree identities")
    files: list[dict[str, Any]] = []
    directories = 0
    entries = git("ls-tree", "-r", "-t", "-l", "-z", tree).split(b"\0")
    if len(entries) - 1 > MAX_TREE_ENTRIES:
        raise SnapshotError("local Git tree contains too many entries")
    try:
        for entry in entries:
            if not entry:
                continue
            raw_metadata, raw_path = entry.split(b"\t", 1)
            mode, kind, digest, size = raw_metadata.decode("ascii").split()
            path = _safe_relative_path(raw_path.decode("utf-8")).as_posix()
            if kind == "tree" and mode == "040000":
                directories += 1
                continue
            if kind != "blob" or mode not in ALLOWED_FILE_MODES:
                raise SnapshotError(f"unsupported local Git tree entry: {path}")
            files.append({"path": path, "mode": mode, "sha1": digest, "bytes": int(size)})
        metadata = git("show", "--no-patch", "--format=%cI%n%s", commit).decode("utf-8").splitlines()
    except (UnicodeError, ValueError) as exc:
        raise SnapshotError(f"invalid local Git tree metadata: {exc}") from exc
    files.sort(key=lambda item: item["path"])
    _validated_file_map(files)
    return {
        "ref": ref, "commit": commit, "tree": tree,
        "commit_date": metadata[0], "commit_message": metadata[1] if len(metadata) > 1 else "",
        "commit_verified": False, "metadata_source": "local-git-object-store",
        "directory_count": directories, "files": files,
    }


def _extract_archive(archive: Path, destination: Path, files: list[dict[str, Any]]) -> None:
    expected = _validated_file_map(files)
    allowed_directories = {
        parent.as_posix()
        for relative in expected
        for parent in PurePosixPath(relative).parents
        if parent != PurePosixPath(".")
    }
    extracted: set[str] = set()
    destination.mkdir(parents=True, exist_ok=False)
    root_prefix: str | None = None

    try:
        with tarfile.open(archive, mode="r:gz") as bundle:
            archive_entries = 0
            for member in bundle:
                archive_entries += 1
                if archive_entries > MAX_TREE_ENTRIES + 1:
                    raise SnapshotError("upstream archive contains too many entries")
                raw = _safe_relative_path(member.name)
                if root_prefix is None:
                    root_prefix = raw.parts[0]
                if raw.parts[0] != root_prefix or len(raw.parts) == 1:
                    if member.isdir() and raw.parts[0] == root_prefix:
                        continue
                    raise SnapshotError("archive does not contain exactly one top-level directory")
                relative = PurePosixPath(*raw.parts[1:])
                relative_text = relative.as_posix()
                target = destination.joinpath(*relative.parts)
                if member.isdir():
                    if relative_text not in allowed_directories:
                        raise SnapshotError(f"archive contains an unlisted directory: {relative_text}")
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                if not member.isfile():
                    raise SnapshotError(f"archive contains a link or special entry: {member.name}")
                if relative_text not in expected:
                    raise SnapshotError(f"archive contains an unlisted upstream file: {relative_text}")
                if relative_text in extracted:
                    raise SnapshotError(f"archive contains a duplicate file: {relative_text}")
                expected_size = expected[relative_text]["bytes"]
                if member.size != expected_size:
                    raise SnapshotError(f"archive file size differs from Git tree: {relative_text}")
                target.parent.mkdir(parents=True, exist_ok=True)
                source = bundle.extractfile(member)
                if source is None:
                    raise SnapshotError(f"archive file could not be read: {relative_text}")
                with source, target.open("wb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
                extracted.add(relative_text)

        missing = sorted(set(expected) - extracted)
        if missing:
            raise SnapshotError(f"archive omitted {len(missing)} upstream files; first={missing[0]}")
        _verify_files(destination, files)
        for item in files:
            path = destination.joinpath(*PurePosixPath(item["path"]).parts)
            current_mode = path.stat().st_mode
            if item["mode"] == "100755":
                path.chmod(current_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            else:
                path.chmod(current_mode & ~(stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH))
    except BaseException:
        _remove_path(destination)
        raise


def _listed_files(root: Path) -> set[str]:
    """List only regular files and reject every link, junction, or special node."""
    if _is_reparse_point(root):
        raise SnapshotError(f"snapshot root must not be a link or junction: {root}")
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
                        raise SnapshotError("snapshot tree contains too many entries")
                    path = Path(entry.path)
                    relative = prefix / entry.name
                    info = entry.stat(follow_symlinks=False)
                    attributes = getattr(info, "st_file_attributes", 0)
                    reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                    if entry.is_symlink() or bool(attributes & reparse_flag):
                        raise SnapshotError(
                            f"snapshot contains a link or junction: {relative.as_posix()}"
                        )
                    if stat.S_ISDIR(info.st_mode):
                        pending.append((path, relative))
                    elif stat.S_ISREG(info.st_mode):
                        files.add(relative.as_posix())
                        total_bytes += info.st_size
                        if len(files) > MAX_FILE_COUNT or total_bytes > MAX_TREE_BYTES:
                            raise SnapshotError("snapshot tree exceeds the configured limits")
                    else:
                        raise SnapshotError(
                            f"snapshot contains a special entry: {relative.as_posix()}"
                        )
        except OSError as exc:
            raise SnapshotError(f"snapshot directory could not be scanned: {directory}: {exc}") from exc
    return files


def _verify_files(root: Path, files: Iterable[dict[str, Any]]) -> dict[str, Any]:
    if not root.is_dir() or _is_reparse_point(root):
        raise SnapshotError(f"snapshot root must be a real directory: {root}")
    expected = _validated_file_map(files)
    actual = _listed_files(root)
    if actual != set(expected):
        missing = sorted(set(expected) - actual)
        extra = sorted(actual - set(expected))
        raise SnapshotError(
            f"snapshot file set differs: missing={missing[:3]!r} extra={extra[:3]!r}"
        )
    total_bytes = 0
    for relative, item in expected.items():
        path = root.joinpath(*PurePosixPath(relative).parts)
        if path.is_symlink():
            raise SnapshotError(f"snapshot contains an unexpected symbolic link: {relative}")
        digest, size = _git_blob_sha1_file(path, int(item["bytes"]))
        if digest != item.get("sha1") or size != item.get("bytes"):
            raise SnapshotError(f"snapshot blob identity differs: {relative}")
        total_bytes += size
    return {"file_count": len(expected), "total_bytes": total_bytes}


def _load_manifest(path: Path = MANIFEST_PATH) -> dict[str, Any]:
    payload = _load_bounded_json_object(path, "snapshot manifest")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise SnapshotError("snapshot manifest schema is unsupported")
    return payload


def verify_snapshot(
    root: Path = SNAPSHOT_ROOT,
    manifest_path: Path = MANIFEST_PATH,
) -> dict[str, Any]:
    manifest = _load_manifest(manifest_path)
    upstream = manifest.get("upstream") if isinstance(manifest.get("upstream"), dict) else {}
    snapshot = manifest.get("snapshot") if isinstance(manifest.get("snapshot"), dict) else {}
    package = manifest.get("package") if isinstance(manifest.get("package"), dict) else {}
    files = snapshot.get("files")
    if (
        manifest.get("project") != "archify"
        or upstream.get("repository") != UPSTREAM_REPOSITORY
        or not isinstance(upstream.get("commit"), str)
        or re.fullmatch(r"[0-9a-f]{40}", upstream["commit"]) is None
        or not isinstance(upstream.get("tree"), str)
        or re.fullmatch(r"[0-9a-f]{40}", upstream["tree"]) is None
        or not isinstance(files, list)
    ):
        raise SnapshotError("snapshot manifest does not identify the supported upstream tree")
    summary = _verify_files(root, files)
    file_count = snapshot.get("file_count")
    total_bytes = snapshot.get("total_bytes")
    if (
        isinstance(file_count, bool)
        or not isinstance(file_count, int)
        or file_count < 0
        or isinstance(total_bytes, bool)
        or not isinstance(total_bytes, int)
        or total_bytes < 0
        or summary["file_count"] != file_count
        or summary["total_bytes"] != total_bytes
    ):
        raise SnapshotError("snapshot manifest aggregate counts differ")
    if not isinstance(package.get("path"), str):
        raise SnapshotError("Archify package metadata path is invalid")
    package_relative = _safe_relative_path(package["path"])
    if package_relative.as_posix() != "archify/package.json":
        raise SnapshotError("Archify package metadata path is unsupported")
    package_path = root.joinpath(*package_relative.parts)
    package_json = _load_bounded_json_object(package_path, "Archify package metadata")
    if (
        package_json.get("name") != "archify"
        or package.get("name") != "archify"
        or package_json.get("version") != package.get("version")
        or not isinstance(package_json.get("bin"), dict)
        or package_json["bin"].get("archify") != package.get("bin")
        or package.get("bin") != SUPPORTED_PACKAGE_BIN
    ):
        raise SnapshotError("Archify package metadata differs from the snapshot manifest")
    version = _version_tuple(package.get("version"))
    if not ((2, 15, 0) <= version < (3, 0, 0) or version in SUPPORTED_STABLE_VERSIONS):
        raise SnapshotError("Archify package version is outside the supported range")
    bin_entry = package.get("bin")
    if not isinstance(bin_entry, str):
        raise SnapshotError("Archify package command entry is missing")
    bin_relative = _safe_relative_path(bin_entry)
    package_root = package_path.parent.resolve()
    bin_path = package_root.joinpath(*bin_relative.parts).resolve()
    try:
        bin_path.relative_to(package_root)
    except ValueError as exc:
        raise SnapshotError("Archify package command entry escapes its package") from exc
    expected_files = _validated_file_map(files)
    expected_bin = (package_relative.parent / bin_relative).as_posix()
    if expected_bin not in expected_files or not bin_path.is_file():
        raise SnapshotError("Archify package command entry is not part of the snapshot")
    license_id = package_json.get("license")
    _verify_license_files(root, license_id)
    if upstream.get("license") != license_id:
        raise SnapshotError("Archify license differs from the snapshot manifest")
    return {
        "status": "pass",
        "commit": upstream.get("commit"),
        "tree": upstream.get("tree"),
        "version": package.get("version"),
        **summary,
    }


def _remove_path(path: Path) -> None:
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction) and is_junction():
        os.rmdir(path)
    elif path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
    elif path.exists():
        shutil.rmtree(path)


def _verify_license_files(root: Path, license_id: Any) -> None:
    markers = {
        "MIT": ("MIT License", "Permission is hereby granted, free of charge"),
        "Apache-2.0": ("Apache License", "Version 2.0, January 2004"),
    }
    if not isinstance(license_id, str) or license_id not in markers:
        raise SnapshotError("upstream Archify license requires review")
    for relative in ("LICENSE", "archify/LICENSE"):
        path = root / relative
        if _is_reparse_point(path) or not path.is_file():
            raise SnapshotError("Archify license files are missing or indirect")
        with path.open("rb") as stream:
            data = stream.read(128 * 1024 + 1)
        if len(data) > 128 * 1024:
            raise SnapshotError("Archify license exceeds the byte budget")
        text = data.decode("utf-8")
        if not all(marker in text for marker in markers[license_id]):
            raise SnapshotError("Archify license text differs from the declared license")


def _build_manifest(upstream: dict[str, Any], archive_sha256: str, staging: Path) -> dict[str, Any]:
    package_path = staging / "archify" / "package.json"
    package = _load_bounded_json_object(package_path, "Archify package metadata")
    if package.get("name") != "archify":
        raise SnapshotError("upstream Archify package identity differs")
    _verify_license_files(staging, package.get("license"))
    version = _version_tuple(package.get("version"))
    if not ((2, 15, 0) <= version < (3, 0, 0) or version in SUPPORTED_STABLE_VERSIONS):
        raise SnapshotError("upstream Archify package version is outside the supported range")
    bin_value = package.get("bin")
    bin_entry = bin_value.get("archify") if isinstance(bin_value, dict) else None
    if not isinstance(bin_entry, str) or bin_entry != SUPPORTED_PACKAGE_BIN:
        raise SnapshotError("upstream Archify package does not expose its public command entry")
    bin_relative = _safe_relative_path(bin_entry)
    package_root = (staging / "archify").resolve()
    bin_path = package_root.joinpath(*bin_relative.parts).resolve()
    try:
        bin_path.relative_to(package_root)
    except ValueError as exc:
        raise SnapshotError("upstream Archify command entry escapes its package") from exc
    if not bin_path.is_file():
        raise SnapshotError("upstream Archify package does not expose its public command entry")
    engines = package.get("engines") if isinstance(package.get("engines"), dict) else {}
    files = upstream["files"]
    return {
        "schema_version": SCHEMA_VERSION,
        "project": "archify",
        "upstream": {
            "repository": UPSTREAM_REPOSITORY,
            "url": UPSTREAM_URL,
            "ref": upstream["ref"],
            "commit": upstream["commit"],
            "tree": upstream["tree"],
            "commit_date": upstream["commit_date"],
            "commit_message": upstream["commit_message"],
            "commit_verified": upstream["commit_verified"],
            "metadata_source": upstream.get("metadata_source", "github-api"),
            "license": package["license"],
        },
        "package": {
            "path": "archify/package.json",
            "name": "archify",
            "version": str(package.get("version") or ""),
            "node": str(engines.get("node") or ""),
            "bin": bin_entry,
        },
        "snapshot": {
            "path": "3rd-project/archify",
            "method": "github-commit-archive",
            "git_metadata_included": False,
            "archive_sha256": archive_sha256,
            "directory_count": upstream["directory_count"],
            "file_count": len(files),
            "total_bytes": sum(int(item["bytes"]) for item in files),
            "files": files,
        },
    }


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def sync_snapshot(ref: str, *, force: bool = False, source_git: Path | None = None) -> dict[str, Any]:
    THIRD_PROJECT_ROOT.mkdir(parents=True, exist_ok=True)
    if _is_reparse_point(THIRD_PROJECT_ROOT) or not THIRD_PROJECT_ROOT.is_dir():
        raise SnapshotError("3rd-project must be a real directory, not a link or junction")
    root_resolved = THIRD_PROJECT_ROOT.resolve()
    if (
        root_resolved.parent != ROOT.resolve()
        or SNAPSHOT_ROOT.parent.resolve() != root_resolved
        or MANIFEST_PATH.parent.resolve() != root_resolved
    ):
        raise SnapshotError("configured Archify targets escape 3rd-project")
    if SNAPSHOT_ROOT.exists() and not force:
        verify_snapshot()

    upstream = _resolve_upstream_git(ref, source_git) if source_git else _resolve_upstream(ref)
    transaction = uuid.uuid4().hex
    staging = THIRD_PROJECT_ROOT / f".archify-stage-{transaction}"
    backup = THIRD_PROJECT_ROOT / f".archify-backup-{transaction}"
    manifest_staging = THIRD_PROJECT_ROOT / f".archify-manifest-{transaction}.json"
    manifest_backup = THIRD_PROJECT_ROOT / f".archify-manifest-backup-{transaction}.json"
    archive_path: Path | None = None
    old_root_moved = False
    old_manifest_moved = False
    new_root_installed = False
    new_manifest_installed = False
    committed = False

    try:
        with tempfile.NamedTemporaryFile(prefix="archify-upstream-", suffix=".tar.gz", delete=False) as handle:
            archive_path = Path(handle.name)
        archive_sha256 = _download_archive(upstream["commit"], archive_path)
        _extract_archive(archive_path, staging, upstream["files"])
        manifest = _build_manifest(upstream, archive_sha256, staging)
        _write_json(manifest_staging, manifest)

        if SNAPSHOT_ROOT.exists() or SNAPSHOT_ROOT.is_symlink():
            SNAPSHOT_ROOT.rename(backup)
            old_root_moved = True
        if MANIFEST_PATH.exists():
            MANIFEST_PATH.rename(manifest_backup)
            old_manifest_moved = True
        staging.rename(SNAPSHOT_ROOT)
        new_root_installed = True
        manifest_staging.replace(MANIFEST_PATH)
        new_manifest_installed = True
        result = verify_snapshot()
        committed = True
        cleanup_warnings: list[str] = []
        for old_path in (backup, manifest_backup):
            if old_path.exists() or old_path.is_symlink():
                try:
                    _remove_path(old_path)
                except OSError as exc:
                    cleanup_warnings.append(f"old backup retained at {old_path}: {exc}")
        result.pop("status", None)
        response = {"status": "updated", "ref": ref, **result}
        if cleanup_warnings:
            response["warnings"] = cleanup_warnings
        return response
    except BaseException as exc:
        if committed:
            raise
        recovery_errors: list[str] = []
        try:
            if (SNAPSHOT_ROOT.exists() or SNAPSHOT_ROOT.is_symlink()) and new_root_installed:
                _remove_path(SNAPSHOT_ROOT)
        except OSError as recovery_exc:
            recovery_errors.append(f"new snapshot removal failed: {recovery_exc}")
        try:
            if MANIFEST_PATH.exists() and new_manifest_installed:
                _remove_path(MANIFEST_PATH)
        except OSError as recovery_exc:
            recovery_errors.append(f"new manifest removal failed: {recovery_exc}")
        try:
            if old_root_moved and backup.exists() and not SNAPSHOT_ROOT.exists():
                backup.rename(SNAPSHOT_ROOT)
        except OSError as recovery_exc:
            recovery_errors.append(f"old snapshot restore failed: {recovery_exc}")
        try:
            if old_manifest_moved and manifest_backup.exists() and not MANIFEST_PATH.exists():
                manifest_backup.rename(MANIFEST_PATH)
        except OSError as recovery_exc:
            recovery_errors.append(f"old manifest restore failed: {recovery_exc}")
        if recovery_errors:
            raise SnapshotError(
                "snapshot update failed and automatic recovery was incomplete; "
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
        if archive_path is not None:
            archive_path.unlink(missing_ok=True)


def check_upstream(ref: str | None = None, *, source_git: Path | None = None) -> dict[str, Any]:
    local = verify_snapshot()
    manifest = _load_manifest()
    upstream_manifest = manifest["upstream"]
    requested_ref = ref or str(upstream_manifest.get("ref") or "main")
    remote = _resolve_upstream_git(requested_ref, source_git) if source_git else _resolve_upstream(requested_ref)
    return {
        "status": "update_available" if remote["commit"] != local["commit"] else "current",
        "ref": requested_ref,
        "local_commit": local["commit"],
        "remote_commit": remote["commit"],
        "remote_tree": remote["tree"],
    }


def _print_result(payload: dict[str, Any], output_format: str) -> None:
    if output_format == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True))
        return
    details = " ".join(f"{key}={value}" for key, value in payload.items())
    print(details)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Maintain the complete Archify source snapshot without creating Git branches or refs."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    verify_parser = subparsers.add_parser("verify", help="verify the local snapshot against recorded Git blobs")
    verify_parser.add_argument("--format", choices=("json", "text"), default="text")
    check_parser = subparsers.add_parser("check-upstream", help="compare the pinned commit with an upstream ref")
    check_parser.add_argument("--ref")
    check_parser.add_argument("--source-git", type=Path, help="read commit/tree identities from a local Git object store instead of the GitHub API")
    check_parser.add_argument("--format", choices=("json", "text"), default="text")
    sync_parser = subparsers.add_parser("sync", help="download and atomically replace the complete snapshot")
    sync_parser.add_argument("--ref", default="main")
    sync_parser.add_argument("--source-git", type=Path, help="read commit/tree identities from local Git; the official commit archive is still downloaded and verified")
    sync_parser.add_argument("--force", action="store_true", help="replace a locally modified snapshot")
    sync_parser.add_argument("--format", choices=("json", "text"), default="text")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "verify":
            result = verify_snapshot()
        elif args.command == "check-upstream":
            result = check_upstream(args.ref, source_git=args.source_git)
        else:
            result = sync_snapshot(args.ref, force=args.force, source_git=args.source_git)
        _print_result(result, args.format)
        return 0
    except SnapshotError as exc:
        payload = {"status": "blocked", "reason": str(exc)}
        _print_result(payload, getattr(args, "format", "text"))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
