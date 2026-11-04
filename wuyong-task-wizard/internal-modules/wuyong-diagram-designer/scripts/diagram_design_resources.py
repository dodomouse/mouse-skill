#!/usr/bin/env python3
"""Install and resolve pinned Diagram Design resources without executing them."""

from __future__ import annotations

import argparse
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import ssl
import stat
import sys
import tempfile
import unicodedata
import urllib.error
import urllib.request
import zipfile


MANAGED_DIRECTORY = ".wuyong-diagram-design"
RECEIPT_NAME = ".wuyong-diagram-design.json"
DEFAULT_LOCK = Path(__file__).resolve().parents[1] / "templates/diagram-design-lock.json"
SKILL_PREFIX = "skills/diagram-design/"
MAX_ARCHIVE_BYTES = 256 * 1024 * 1024
MAX_EXPANDED_BYTES = 512 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 30_000
MAX_LOCK_BYTES = 4 * 1024 * 1024
CHUNK_BYTES = 1024 * 1024


class ResourceError(RuntimeError):
    """A resource identity, path, or installation could not be verified."""


def _absolute(path: Path | str) -> Path:
    return Path(os.path.abspath(Path(path).expanduser()))


def _indirect(metadata: os.stat_result) -> bool:
    return stat.S_ISLNK(metadata.st_mode) or bool(
        getattr(metadata, "st_file_attributes", 0)
        & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _plain_ancestry(path: Path) -> None:
    for item in (*reversed(path.parents), path):
        try:
            metadata = item.lstat()
        except FileNotFoundError:
            continue
        if _indirect(metadata):
            raise ResourceError(f"indirect resource path is forbidden: {item}")
        if item != path and not stat.S_ISDIR(metadata.st_mode):
            raise ResourceError(f"resource ancestor is not a directory: {item}")


def _plain_file(path: Path) -> None:
    _plain_ancestry(path)
    if not stat.S_ISREG(path.lstat().st_mode):
        raise ResourceError(f"resource is not a regular file: {path}")


def _read(path: Path, limit: int) -> bytes:
    _plain_file(path)
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(descriptor, "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ResourceError(f"resource is not a regular file: {path}")
        data = source.read(limit + 1)
    if len(data) > limit:
        raise ResourceError(f"resource exceeds byte limit: {path}")
    return data


def _sha256(path: Path, limit: int) -> tuple[str, int]:
    _plain_file(path)
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    digest = hashlib.sha256()
    count = 0
    with os.fdopen(descriptor, "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ResourceError(f"resource is not a regular file: {path}")
        while chunk := source.read(CHUNK_BYTES):
            count += len(chunk)
            if count > limit:
                raise ResourceError(f"resource exceeds byte limit: {path}")
            digest.update(chunk)
    return digest.hexdigest(), count


def _relative(value: str) -> str:
    if not isinstance(value, str) or not value or any(c in value for c in '\\\x00:<>"|?*'):
        raise ResourceError(f"unsafe resource relative path: {value!r}")
    path = PurePosixPath(value)
    if path.is_absolute() or any(p in {"", ".", ".."} for p in value.split("/")):
        raise ResourceError(f"unsafe resource relative path: {value!r}")
    if any(p.endswith((" ", ".")) for p in path.parts):
        raise ResourceError(f"ambiguous resource relative path: {value!r}")
    reserved = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
    if any(p.split(".", 1)[0].upper() in reserved for p in path.parts):
        raise ResourceError(f"reserved resource relative path: {value!r}")
    return value


def load_lock(lock_path: Path | str | None = None) -> dict:
    lock = json.loads(_read(_absolute(lock_path or DEFAULT_LOCK), MAX_LOCK_BYTES))
    if not isinstance(lock, dict):
        raise ResourceError("resource lock must be an object")
    commit = lock.get("git_commit")
    if not isinstance(commit, str) or not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ResourceError("resource lock requires a full fixed Git commit")
    if not isinstance(lock.get("version"), str) or not lock["version"]:
        raise ResourceError("resource lock version is missing")
    expected_url = f"https://codeload.github.com/cathrynlavery/diagram-design/zip/{commit}"
    if lock.get("archive_url") != expected_url:
        raise ResourceError("resource lock archive URL is not the fixed official source")
    if lock.get("archive_prefix") != f"diagram-design-{commit}/":
        raise ResourceError("resource lock archive prefix does not match the commit")
    if not re.fullmatch(r"[0-9a-f]{64}", str(lock.get("archive_sha256", ""))):
        raise ResourceError("resource lock archive SHA-256 is invalid")
    size = lock.get("archive_size_bytes")
    if type(size) is not int or not 0 < size <= MAX_ARCHIVE_BYTES:
        raise ResourceError("resource lock archive size is outside the byte budget")
    files = lock.get("files")
    if not isinstance(files, dict) or not 0 < len(files) <= MAX_ARCHIVE_ENTRIES:
        raise ResourceError("resource lock files must be a bounded nonempty mapping")
    identities = set()
    for name, digest in files.items():
        _relative(name)
        if name != "LICENSE" and not name.startswith(SKILL_PREFIX):
            raise ResourceError(f"resource lock path is outside the selected payload: {name}")
        identity = unicodedata.normalize("NFC", name).casefold()
        if identity in identities:
            raise ResourceError(f"resource lock contains ambiguous paths: {name}")
        identities.add(identity)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ResourceError(f"resource lock file SHA-256 is invalid: {name}")
    if not {"LICENSE", SKILL_PREFIX + "SKILL.md"} <= files.keys():
        raise ResourceError("resource lock is missing its license or Skill entry")
    if not any(name.startswith(SKILL_PREFIX + "references/") for name in files):
        raise ResourceError("resource lock is missing design references")
    return lock


def _receipt(lock: dict) -> dict:
    return {
        "schema_version": "wuyong-diagram-design-resource/v1",
        "version": lock["version"],
        "git_commit": lock["git_commit"],
        "archive_sha256": lock["archive_sha256"],
        "files": lock["files"],
    }


def _paths(skills_root: Path | str, lock: dict) -> tuple[Path, Path]:
    root = _absolute(skills_root)
    _plain_ancestry(root)
    managed = root / MANAGED_DIRECTORY
    target = managed / lock["git_commit"]
    _plain_ancestry(target)
    return managed, target


def _inspect(target: Path, lock: dict) -> dict:
    _plain_ancestry(target)
    if not target.is_dir():
        raise ResourceError(f"Diagram Design resources are missing: {target}")
    expected_files = {*lock["files"], RECEIPT_NAME}
    expected_directories = set()
    for name in expected_files:
        expected_directories.update(str(p) for p in PurePosixPath(name).parents if str(p) != ".")
    found_files = set()
    found_directories = set()
    for directory, subdirectories, filenames in os.walk(target, followlinks=False):
        for name in (*subdirectories, *filenames):
            path = Path(directory) / name
            metadata = path.lstat()
            if _indirect(metadata):
                raise ResourceError(f"indirect installed resource is forbidden: {path}")
            relative = path.relative_to(target).as_posix()
            if stat.S_ISDIR(metadata.st_mode):
                found_directories.add(relative)
            elif stat.S_ISREG(metadata.st_mode):
                found_files.add(relative)
            else:
                raise ResourceError(f"unsupported installed resource type: {path}")
            if len(found_files) + len(found_directories) > MAX_ARCHIVE_ENTRIES:
                raise ResourceError("installed resource tree exceeds the entry budget")
    if found_files != expected_files or found_directories != expected_directories:
        raise ResourceError("installed resource file/directory set differs from the fixed lock; preserved")
    receipt = json.loads(_read(target / RECEIPT_NAME, MAX_LOCK_BYTES))
    if receipt != _receipt(lock):
        raise ResourceError("installed resource receipt differs from the fixed lock; preserved")
    total = 0
    for name, expected in lock["files"].items():
        actual, count = _sha256(target / name, MAX_EXPANDED_BYTES - total)
        total += count
        if actual != expected:
            raise ResourceError(f"installed resource digest mismatch; preserved: {name}")
    return {
        "status": "present",
        "version": lock["version"],
        "git_commit": lock["git_commit"],
        "managed_root": str(target.parent),
        "resource_root": str(target),
        "skill_file": str(target / SKILL_PREFIX / "SKILL.md"),
        "references_directory": str(target / SKILL_PREFIX / "references"),
        "receipt_path": str(target / RECEIPT_NAME),
        "file_count": len(lock["files"]),
        "total_bytes": total,
    }


def inspect_resources(skills_root: Path | str, *, lock_path: Path | str | None = None) -> dict:
    lock = load_lock(lock_path)
    _, target = _paths(skills_root, lock)
    return _inspect(target, lock)


def _trusted_system_ca_files() -> list[Path]:
    """Fixed OS trust stores for Python builds whose own CA bundle is absent."""
    if sys.platform == "darwin":
        candidates = [Path("/etc/ssl/cert.pem")]
    elif sys.platform.startswith("linux"):
        candidates = [Path("/etc/ssl/certs/ca-certificates.crt"), Path("/etc/pki/tls/certs/ca-bundle.crt"), Path("/etc/ssl/cert.pem")]
    else:
        return []  # Python's normal Windows context reads the native CA store.
    trusted = []
    for path in candidates:
        try:
            # macOS's system /etc is itself a root-owned alias of /private/etc.
            # Resolve only these fixed OS paths, then require root-controlled
            # ancestry; task/resource paths retain the strict no-link policy.
            resolved = path.resolve(strict=True)
            _plain_file(resolved)
            chain = [resolved, *resolved.parents]
            if all(item.stat().st_uid == 0 and not item.stat().st_mode & 0o022 for item in chain):
                trusted.append(resolved)
        except (OSError, ResourceError):
            continue
    return trusted


def _open_download(request: urllib.request.Request):
    try:
        return urllib.request.urlopen(request, timeout=60)
    except urllib.error.URLError as original:
        if not isinstance(original.reason, ssl.SSLCertVerificationError):
            raise
        for ca_file in _trusted_system_ca_files():
            context = ssl.create_default_context(cafile=str(ca_file))
            # create_default_context retains CERT_REQUIRED and hostname checks.
            try:
                return urllib.request.urlopen(request, context=context, timeout=60)
            except urllib.error.URLError as retry:
                if not isinstance(retry.reason, ssl.SSLCertVerificationError):
                    raise
        raise original


def _download(lock: dict, target: Path) -> None:
    request = urllib.request.Request(lock["archive_url"], headers={"User-Agent": "mouse-skill-diagram-design/1"})
    with _open_download(request) as response, target.open("xb") as output:
        if response.geturl() != lock["archive_url"]:
            raise ResourceError("resource download redirected outside its fixed URL")
        total = 0
        while chunk := response.read(CHUNK_BYTES):
            total += len(chunk)
            if total > lock["archive_size_bytes"]:
                raise ResourceError("resource download exceeds its locked byte size")
            output.write(chunk)


def _extract(archive: Path, stage: Path, lock: dict) -> None:
    digest, count = _sha256(archive, MAX_ARCHIVE_BYTES)
    if digest != lock["archive_sha256"] or count != lock["archive_size_bytes"]:
        raise ResourceError("resource archive size or SHA-256 differs from the fixed lock")
    with zipfile.ZipFile(archive) as bundle:
        members = bundle.infolist()
        if len(members) > MAX_ARCHIVE_ENTRIES:
            raise ResourceError("resource archive exceeds the entry budget")
        selected = {}
        seen = set()
        expanded = 0
        for member in members:
            name = member.filename.rstrip("/") if member.is_dir() else member.filename
            _relative(name)
            identity = unicodedata.normalize("NFC", name).casefold()
            if identity in seen:
                raise ResourceError(f"duplicate or ambiguous archive member: {name}")
            seen.add(identity)
            mode = member.external_attr >> 16
            kind = stat.S_IFMT(mode)
            if kind not in {0, stat.S_IFREG, stat.S_IFDIR} or member.flag_bits & 1:
                raise ResourceError(f"links, special or encrypted archive members are forbidden: {name}")
            if (kind == stat.S_IFDIR) != member.is_dir() and kind:
                raise ResourceError(f"archive member type is inconsistent: {name}")
            if name == lock["archive_prefix"].rstrip("/") and member.is_dir():
                continue
            if not name.startswith(lock["archive_prefix"]):
                raise ResourceError(f"archive member escapes its fixed prefix: {name}")
            relative = name[len(lock["archive_prefix"]):]
            expanded += member.file_size
            if expanded > MAX_EXPANDED_BYTES:
                raise ResourceError("resource archive exceeds the expanded byte budget")
            if not member.is_dir() and (relative == "LICENSE" or relative.startswith(SKILL_PREFIX)):
                selected[relative] = member
        if selected.keys() != lock["files"].keys():
            raise ResourceError("archive selected payload differs from the complete fixed file set")
        for name, member in selected.items():
            destination = stage / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            count = 0
            with bundle.open(member) as source, destination.open("xb") as output:
                while chunk := source.read(CHUNK_BYTES):
                    count += len(chunk)
                    if count > member.file_size:
                        raise ResourceError(f"archive member exceeds its declared size: {name}")
                    digest.update(chunk)
                    output.write(chunk)
            if count != member.file_size or digest.hexdigest() != lock["files"][name]:
                raise ResourceError(f"archive member SHA-256 differs from the fixed lock: {name}")
            destination.chmod(0o644 | ((member.external_attr >> 16) & 0o111))
    (stage / RECEIPT_NAME).write_text(json.dumps(_receipt(lock), ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _claim_directory(source: Path, target: Path) -> None:
    """Atomic publication that cannot replace a concurrently created target."""
    if source.parent != target.parent:
        raise ResourceError("resource publication must remain in one managed directory")
    _plain_ancestry(source.parent)
    if os.name == "nt":
        os.rename(source, target)  # Windows rename never replaces an existing target.
        return
    library = ctypes.CDLL(None, use_errno=True)
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    parent_fd = os.open(source.parent, flags)
    try:
        if sys.platform == "darwin":
            rename = library.renameatx_np
            exclusive = 4  # RENAME_EXCL
        elif sys.platform.startswith("linux"):
            rename = library.renameat2
            exclusive = 1  # RENAME_NOREPLACE
        else:
            raise ResourceError("atomic no-replace resource publication is unavailable on this platform")
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        if rename(parent_fd, os.fsencode(source.name), parent_fd, os.fsencode(target.name), exclusive) != 0:
            code = ctypes.get_errno()
            raise OSError(code, os.strerror(code), str(target))
    except AttributeError as exc:
        raise ResourceError("atomic no-replace resource publication is unavailable") from exc
    finally:
        os.close(parent_fd)


def install_resources(
    skills_root: Path | str,
    *,
    mode: str = "ensure",
    archive: Path | str | None = None,
    lock_path: Path | str | None = None,
) -> dict:
    if mode not in {"ensure", "check", "plan"}:
        raise ResourceError(f"unsupported resource mode: {mode}")
    lock = load_lock(lock_path)
    managed, target = _paths(skills_root, lock)
    if os.path.lexists(target):
        result = _inspect(target, lock)
        return {**result, "status": "planned", "action": "none"} if mode == "plan" else result
    if mode == "check":
        raise ResourceError(f"Diagram Design resources are missing: {target}")
    if mode == "plan":
        return {"status": "planned", "action": "install", "version": lock["version"], "git_commit": lock["git_commit"],
                "managed_root": str(managed), "resource_root": str(target), "archive_url": lock["archive_url"],
                "archive": str(_absolute(archive)) if archive is not None else None}
    managed.mkdir(parents=True, exist_ok=True, mode=0o700)
    _plain_ancestry(managed)
    stage = Path(tempfile.mkdtemp(prefix=".stage-", dir=managed))
    stage_identity = (stage.stat().st_dev, stage.stat().st_ino)
    try:
        if archive is None:
            download = stage / ".download.zip"
            _download(lock, download)
            _extract(download, stage, lock)
            download.unlink()
        else:
            _extract(_absolute(archive), stage, lock)
        _inspect(stage, lock)
        _plain_ancestry(target)
        try:
            _claim_directory(stage, target)
        except OSError as exc:
            if exc.errno not in {errno.EEXIST, errno.ENOTEMPTY}:
                raise
            return _inspect(target, lock)
        return {**_inspect(target, lock), "status": "installed"}
    finally:
        if os.path.lexists(stage):
            _plain_ancestry(stage)
            metadata = stage.lstat()
            if (metadata.st_dev, metadata.st_ino) != stage_identity:
                raise ResourceError("resource private staging identity changed; preserved")
            shutil.rmtree(stage)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skills-root", required=True)
    parser.add_argument("--mode", choices=("ensure", "check", "plan"), default="ensure")
    parser.add_argument("--archive", help="Previously downloaded fixed ZIP; disables downloading")
    args = parser.parse_args(argv)
    try:
        result = install_resources(args.skills_root, mode=args.mode, archive=args.archive)
    except Exception as exc:
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
