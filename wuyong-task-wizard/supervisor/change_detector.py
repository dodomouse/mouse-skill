"""Detect real file content changes around worker execution."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

from .compat import dataclass


IGNORED_PREFIXES = (
    ".wuyong/supervisor/",
    ".git/",
    "__pycache__/",
    "node_modules/",
    "dist/",
    "build/",
    ".next/",
    "target/",
    ".venv/",
    "venv/",
    ".mypy_cache/",
    ".pytest_cache/",
    ".ruff_cache/",
    "coverage/",
)
IGNORED_DIR_NAMES = {
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    ".next",
    "target",
    ".venv",
    "venv",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    "coverage",
}
IGNORED_BASENAMES = {".coverage", ".DS_Store"}
IGNORED_SUFFIXES = (".pyc",)


@dataclass(frozen=True, slots=True)
class FileFingerprint:
    path: str
    exists: bool
    size: int
    mtime_ns: int
    sha256: str | None = None


@dataclass(slots=True)
class ChangeSnapshot:
    git: bool
    files: dict[str, FileFingerprint]
    git_status: set[str]


def _rel(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _ignored(path: str) -> bool:
    normalized = path.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    if normalized in IGNORED_BASENAMES:
        return True
    if any(normalized.startswith(prefix) for prefix in IGNORED_PREFIXES):
        return True
    if any(part in IGNORED_DIR_NAMES for part in normalized.split("/")):
        return True
    return normalized.endswith(IGNORED_SUFFIXES)


class ChangeDetector:
    def __init__(self, repo_root: Path):
        self.repo_root = repo_root.resolve()

    def snapshot(self) -> ChangeSnapshot:
        git_status: set[str] = set()
        git = (self.repo_root / ".git").exists()
        if git:
            result = subprocess.run(
                ["git", "status", "--porcelain", "--untracked-files=all"],
                cwd=self.repo_root,
                text=True,
                encoding="utf-8",
                errors="replace",
                capture_output=True,
                check=False,
            )
            if result.returncode == 0:
                git_status = self._parse_git_status(result.stdout)
        files = self._fingerprint_files()
        return ChangeSnapshot(git=git, files=files, git_status=git_status)

    def changed_between(self, before: ChangeSnapshot, after: ChangeSnapshot) -> list[str]:
        changed: set[str] = set(after.git_status.difference(before.git_status))
        all_paths = set(before.files) | set(after.files)
        for path in all_paths:
            if _ignored(path):
                continue
            if before.files.get(path) != after.files.get(path):
                changed.add(path)
        return sorted(path for path in changed if not _ignored(path))

    def _fingerprint_files(self) -> dict[str, FileFingerprint]:
        files: dict[str, FileFingerprint] = {}
        for dirpath, dirnames, filenames in os.walk(self.repo_root):
            directory = Path(dirpath)
            kept_dirs: list[str] = []
            for dirname in dirnames:
                child = directory / dirname
                try:
                    rel_dir = _rel(child, self.repo_root)
                except ValueError:
                    continue
                if not _ignored(rel_dir):
                    kept_dirs.append(dirname)
            dirnames[:] = kept_dirs
            for filename in filenames:
                path = directory / filename
                rel = _rel(path, self.repo_root)
                if _ignored(rel):
                    continue
                try:
                    stat = path.stat()
                    files[rel] = FileFingerprint(
                        path=rel,
                        exists=True,
                        size=stat.st_size,
                        mtime_ns=stat.st_mtime_ns,
                        sha256=self._sha256(path),
                    )
                except OSError:
                    files[rel] = FileFingerprint(path=rel, exists=False, size=0, mtime_ns=0, sha256=None)
        return files

    def _sha256(self, path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _parse_git_status(self, text: str) -> set[str]:
        files: set[str] = set()
        for line in text.splitlines():
            if not line:
                continue
            path = line[3:] if len(line) > 3 else line
            if " -> " in path:
                path = path.split(" -> ", 1)[1]
            path = path.strip()
            if path and not _ignored(path):
                files.add(path)
        return files
