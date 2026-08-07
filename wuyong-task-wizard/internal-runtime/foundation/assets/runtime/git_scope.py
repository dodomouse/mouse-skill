#!/usr/bin/env python3
"""Real Git baseline, diff, and temporary Scope Session support."""

from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
import time
from typing import Any, Mapping
import uuid


SESSION_ROOT_ENV = "WUYONG_SCOPE_SESSION_ROOT"
SESSION_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
SESSION_LOCK_TIMEOUT_SECONDS = 1.0
SESSION_LOCK_POLL_SECONDS = 0.01
REPOSITORY_INDEX_SCHEMA_VERSION = 1
VOLATILE_IGNORED_SEGMENTS = frozenset(
    {
        ".gradle",
        ".cache",
        ".mypy_cache",
        ".nox",
        ".pnpm-store",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        ".yarn",
        "__pycache__",
        "build",
        "cache",
        "codex_artifact",
        "codex_context",
        "coverage",
        "dist",
        "node_modules",
        "out",
        "target",
        "venv",
    }
)
VOLATILE_IGNORED_BASENAMES = frozenset(
    {
        ".coverage",
        ".DS_Store",
    }
)


class GitScopeError(RuntimeError):
    """Raised when Git facts or a Scope Session cannot be trusted."""


def stable_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")


def sha256_value(value: Any) -> str:
    return hashlib.sha256(stable_json_bytes(value)).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _decode_path(raw: bytes) -> str:
    return os.fsdecode(raw).replace("\\", "/")


def normalize_repo_path(value: Any, *, allow_directory: bool = False) -> str:
    """Return a repository-relative POSIX path or reject it."""

    if not isinstance(value, str):
        raise GitScopeError("path must be a string")
    raw = value.strip().replace("\\", "/")
    if not raw or "\x00" in raw:
        raise GitScopeError("path must be a non-empty string without NUL")
    if raw.startswith(("/", "//")) or re.match(r"^[A-Za-z]:", raw):
        raise GitScopeError(f"absolute path is forbidden: {value}")
    trailing_slash = raw.endswith("/")
    parts = raw.split("/")
    path_parts = parts[:-1] if trailing_slash else parts
    if any(part in {"", ".", ".."} for part in path_parts):
        raise GitScopeError(f"path must be normalized and repository-relative: {value}")
    normalized = PurePosixPath(raw).as_posix()
    if normalized in {"", "."} or normalized.startswith("../"):
        raise GitScopeError(f"path escapes repository root: {value}")
    if trailing_slash:
        if not allow_directory:
            raise GitScopeError(f"directory path is not allowed here: {value}")
        normalized += "/"
    return normalized


def _run_git(root: Path, args: list[str], *, check: bool = True) -> bytes:
    completed = subprocess.run(
        ["git", *args],
        cwd=str(root),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if check and completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", errors="replace").strip()
        raise GitScopeError(f"git {' '.join(args)} failed: {detail}")
    return completed.stdout


def repository_root(path: Path) -> Path:
    try:
        raw = _run_git(path.resolve(), ["rev-parse", "--show-toplevel"])
    except (OSError, GitScopeError) as exc:
        raise GitScopeError(f"not a Git repository: {path}") from exc
    return Path(os.fsdecode(raw).strip()).resolve()


def _nul_paths(raw: bytes) -> list[str]:
    return [
        normalize_repo_path(_decode_path(item))
        for item in raw.split(b"\0")
        if item
    ]


def _is_volatile_ignored_path(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return bool(
        set(parts) & VOLATILE_IGNORED_SEGMENTS
        or (parts and parts[-1] in VOLATILE_IGNORED_BASENAMES)
        or (parts and parts[-1].endswith((".pyc", ".pyo")))
    )


def _scope_path_key(path: str, *, case_sensitive: bool) -> str:
    return path if case_sensitive else path.casefold()


def _path_inside_root(
    path: str,
    root: str,
    *,
    case_sensitive: bool,
) -> bool:
    normalized_path = _scope_path_key(path.rstrip("/"), case_sensitive=case_sensitive)
    normalized_root = _scope_path_key(root.rstrip("/"), case_sensitive=case_sensitive)
    return normalized_path == normalized_root or normalized_path.startswith(
        normalized_root + "/"
    )


def _has_forced_descendant(
    directory: str,
    forced_paths: set[str],
    forced_roots: set[str],
    *,
    case_sensitive: bool,
) -> bool:
    prefix = _scope_path_key(
        directory.rstrip("/") + "/",
        case_sensitive=case_sensitive,
    )
    return any(
        _scope_path_key(
            candidate.rstrip("/"),
            case_sensitive=case_sensitive,
        ).startswith(prefix)
        for candidate in forced_paths | forced_roots
    )


def _forced_ignored_path(
    path: str,
    forced_paths: set[str],
    forced_roots: set[str],
    *,
    case_sensitive: bool,
) -> bool:
    normalized = _scope_path_key(
        path.rstrip("/"),
        case_sensitive=case_sensitive,
    )
    return normalized in forced_paths or any(
        _path_inside_root(
            normalized,
            root,
            case_sensitive=case_sensitive,
        )
        for root in forced_roots
    )


def _partition_ignored_paths(
    root: Path,
    *,
    forced_paths: set[str],
    forced_roots: set[str],
    case_sensitive: bool,
) -> tuple[list[str], list[str]]:
    comparison_forced_paths = {
        _scope_path_key(path.rstrip("/"), case_sensitive=case_sensitive)
        for path in forced_paths
    }
    comparison_forced_roots = {
        _scope_path_key(path.rstrip("/"), case_sensitive=case_sensitive)
        for path in forced_roots
    }
    raw_candidates = _run_git(
        root,
        [
            "ls-files",
            "--others",
            "--ignored",
            "--exclude-standard",
            "--directory",
            "--no-empty-directory",
            "-z",
        ],
    )
    monitored: list[str] = []
    excluded: list[str] = []

    def fail_walk(error: OSError) -> None:
        raise GitScopeError(f"cannot enumerate ignored path: {error}") from error

    for raw in raw_candidates.split(b"\0"):
        if not raw:
            continue
        directory = raw.endswith(b"/")
        path = normalize_repo_path(
            _decode_path(raw),
            allow_directory=directory,
        )
        forced = _forced_ignored_path(
            path,
            comparison_forced_paths,
            comparison_forced_roots,
            case_sensitive=case_sensitive,
        )
        forced_descendant = directory and _has_forced_descendant(
            path,
            comparison_forced_paths,
            comparison_forced_roots,
            case_sensitive=case_sensitive,
        )
        volatile_directory = directory and _is_volatile_ignored_path(path)
        if _is_volatile_ignored_path(path) and not forced and not forced_descendant:
            excluded.append(path)
            continue
        if not directory:
            monitored.append(path)
            continue
        if volatile_directory and not forced:
            excluded.append(path)
        forced_root_descendant = any(
            _path_inside_root(
                root_path,
                path,
                case_sensitive=case_sensitive,
            )
            for root_path in comparison_forced_roots
        )
        if volatile_directory and not forced and not forced_root_descendant:
            unresolved_case_variant = False
            for forced_path in forced_paths:
                if not _path_inside_root(
                    forced_path,
                    path,
                    case_sensitive=case_sensitive,
                ):
                    continue
                absolute_forced = root / Path(
                    *PurePosixPath(forced_path).parts
                )
                if absolute_forced.is_file() or absolute_forced.is_symlink():
                    monitored.append(forced_path)
                elif not case_sensitive:
                    unresolved_case_variant = True
            if not unresolved_case_variant:
                continue
        absolute = root / Path(*PurePosixPath(path.rstrip("/")).parts)
        for walk_root, directory_names, file_names in os.walk(
            absolute,
            followlinks=False,
            onerror=fail_walk,
        ):
            walk_path = Path(walk_root)
            kept_directories: list[str] = []
            for name in directory_names:
                relative = (walk_path / name).relative_to(root).as_posix() + "/"
                relative_forced = _forced_ignored_path(
                    relative,
                    comparison_forced_paths,
                    comparison_forced_roots,
                    case_sensitive=case_sensitive,
                )
                if (
                    _is_volatile_ignored_path(relative)
                    and not relative_forced
                    and not _has_forced_descendant(
                        relative,
                        comparison_forced_paths,
                        comparison_forced_roots,
                        case_sensitive=case_sensitive,
                    )
                ):
                    if not volatile_directory:
                        excluded.append(relative)
                else:
                    kept_directories.append(name)
            directory_names[:] = kept_directories
            for name in file_names:
                relative = normalize_repo_path(
                    (walk_path / name).relative_to(root).as_posix()
                )
                if _forced_ignored_path(
                    relative,
                    comparison_forced_paths,
                    comparison_forced_roots,
                    case_sensitive=case_sensitive,
                ):
                    monitored.append(relative)
                elif not volatile_directory:
                    (
                        excluded
                        if _is_volatile_ignored_path(relative)
                        else monitored
                    ).append(relative)
    return sorted(set(monitored)), sorted(set(excluded))


def _ignored_monitoring_scope(
    contract: Mapping[str, Any] | None,
    session: Mapping[str, Any] | None,
) -> tuple[set[str], set[str]]:
    forced_paths: set[str] = set()
    forced_roots: set[str] = set()
    value = contract if isinstance(contract, Mapping) else {}
    for field in (
        "expected_write_paths",
        "authorized_dirty_files",
        "authorized_scope_expansions",
    ):
        for raw in value.get(field) or []:
            forced_paths.add(normalize_repo_path(raw))
    for raw in value.get("no_touch") or []:
        if isinstance(raw, str) and raw.replace("\\", "/").endswith("/"):
            forced_roots.add(
                normalize_repo_path(raw, allow_directory=True).rstrip("/")
            )
        else:
            forced_paths.add(normalize_repo_path(raw))
    for raw in value.get("expected_write_roots") or []:
        if isinstance(raw, Mapping) and raw.get("recursive") is True:
            forced_roots.add(
                normalize_repo_path(
                    raw.get("path"),
                    allow_directory=True,
                ).rstrip("/")
            )
    if isinstance(session, Mapping):
        for field in ("path_authorizations", "scope_expansion_authorizations"):
            records = session.get(field)
            if not isinstance(records, Mapping):
                continue
            for raw in records.values():
                if isinstance(raw, Mapping) and raw.get("file"):
                    forced_paths.add(normalize_repo_path(raw.get("file")))
    return forced_paths, forced_roots


def _parse_porcelain(raw: bytes) -> dict[str, Any]:
    tokens = raw.split(b"\0")
    index = 0
    modified: set[str] = set()
    staged: set[str] = set()
    unstaged: set[str] = set()
    untracked: set[str] = set()
    ignored: set[str] = set()
    deleted: set[str] = set()
    renamed: list[dict[str, str]] = []
    status_codes: dict[str, str] = {}
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        if len(token) < 4 or token[2:3] != b" ":
            raise GitScopeError("unexpected git status --porcelain=v1 -z record")
        code = token[:2].decode("ascii", errors="strict")
        path = normalize_repo_path(_decode_path(token[3:]))
        paths = [path]
        if "R" in code or "C" in code:
            if index >= len(tokens) or not tokens[index]:
                raise GitScopeError("rename/copy status record is missing source path")
            old_path = normalize_repo_path(_decode_path(tokens[index]))
            index += 1
            paths.append(old_path)
            renamed.append({"old": old_path, "new": path})
        for item in paths:
            status_codes[item] = code
            modified.add(item)
        if code == "??":
            untracked.add(path)
        elif code == "!!":
            ignored.add(path)
        else:
            if code[0] != " ":
                staged.update(paths)
            if code[1] != " ":
                unstaged.update(paths)
        if "D" in code:
            deleted.update(paths)
    return {
        "modified_files": sorted(modified),
        "staged_files": sorted(staged),
        "unstaged_files": sorted(unstaged),
        "untracked_files": sorted(untracked),
        "ignored_files": sorted(ignored),
        "deleted_files": sorted(deleted),
        "renamed_files": sorted(renamed, key=lambda item: (item["old"], item["new"])),
        "status_codes": status_codes,
    }


def _patch_atoms(patch: bytes) -> dict[str, list[str]]:
    added: list[str] = []
    removed: list[str] = []
    old_line: int | None = None
    new_line: int | None = None
    for raw_line in patch.splitlines():
        hunk = re.match(rb"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@", raw_line)
        if hunk:
            old_line = int(hunk.group(1))
            new_line = int(hunk.group(2))
            continue
        if old_line is None or new_line is None:
            continue
        if raw_line.startswith((b"+++", b"---")):
            continue
        if raw_line.startswith(b"+"):
            atom = b"+\0" + str(new_line).encode("ascii") + b"\0" + raw_line[1:]
            added.append(hashlib.sha256(atom).hexdigest())
            new_line += 1
        elif raw_line.startswith(b"-"):
            atom = b"-\0" + str(old_line).encode("ascii") + b"\0" + raw_line[1:]
            removed.append(hashlib.sha256(atom).hexdigest())
            old_line += 1
        elif raw_line.startswith(b" "):
            old_line += 1
            new_line += 1
    return {"added": sorted(added), "removed": sorted(removed)}


def _working_tree_fingerprint(absolute: Path) -> dict[str, Any]:
    if absolute.is_symlink():
        content_sha256 = hashlib.sha256(
            os.fsencode(os.readlink(absolute))
        ).hexdigest()
        entry_kind = "symlink"
    elif absolute.is_file():
        digest = hashlib.sha256()
        with absolute.open("rb") as handle:
            while chunk := handle.read(1024 * 1024):
                digest.update(chunk)
        content_sha256 = digest.hexdigest()
        entry_kind = "file"
    else:
        return {
            "entry_kind": "missing",
            "fingerprint": "missing",
        }
    mode = absolute.lstat().st_mode & 0o7777
    return {
        "entry_kind": entry_kind,
        "content_sha256": content_sha256,
        "mode": mode,
        "fingerprint": sha256_value(
            {
                "entry_kind": entry_kind,
                "content_sha256": content_sha256,
                "mode": mode,
            }
        ),
    }


def _file_state(root: Path, path: str, *, kind: str) -> dict[str, Any]:
    if kind in {"untracked", "ignored"}:
        absolute = root / Path(*PurePosixPath(path).parts)
        return {
            "kind": kind,
            **_working_tree_fingerprint(absolute),
            "patch_atoms": {},
        }
    patch = _run_git(
        root,
        ["diff", "--no-ext-diff", "--binary", "HEAD", "--", path],
    )
    return {
        "kind": "tracked",
        "fingerprint": hashlib.sha256(patch).hexdigest(),
        "patch_atoms": _patch_atoms(patch),
    }


def _case_sensitive(root: Path) -> bool:
    completed = subprocess.run(
        ["git", "config", "--bool", "core.ignorecase"],
        cwd=str(root),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
        text=True,
    )
    if completed.returncode == 0:
        value = completed.stdout.strip().lower()
        if value in {"true", "false"}:
            return value == "false"
    return os.name != "nt"


def repository_case_sensitive(path: Path) -> bool:
    """Resolve repository case behavior without capturing a full Git snapshot."""

    try:
        root = repository_root(path)
    except GitScopeError:
        # Preserve the former normalization fallback. Session creation will
        # still fail closed when its authoritative baseline is unavailable.
        return True
    return _case_sensitive(root)


def capture_git_snapshot(
    path: Path,
    *,
    scope_contract: Mapping[str, Any] | None = None,
    scope_session: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Capture required Git facts without shell command composition."""

    try:
        root = repository_root(path)
        case_sensitive = _case_sensitive(root)
        forced_ignored_paths, forced_ignored_roots = _ignored_monitoring_scope(
            scope_contract,
            scope_session,
        )
        head_sha = os.fsdecode(_run_git(root, ["rev-parse", "HEAD"])).strip()
        porcelain = _parse_porcelain(
            _run_git(root, ["status", "--porcelain=v1", "-z", "--untracked-files=all"])
        )
        unstaged = _nul_paths(_run_git(root, ["diff", "--name-only", "-z"]))
        staged = _nul_paths(
            _run_git(root, ["diff", "--cached", "--name-only", "-z"])
        )
        untracked = _nul_paths(
            _run_git(root, ["ls-files", "--others", "--exclude-standard", "-z"])
        )
        ignored, excluded_ignored = _partition_ignored_paths(
            root,
            forced_paths=forced_ignored_paths,
            forced_roots=forced_ignored_roots,
            case_sensitive=case_sensitive,
        )
    except GitScopeError as exc:
        return {
            "scope_baseline_status": "unavailable",
            "reason": str(exc),
            "captured_at": _now(),
        }
    untracked_set = set(untracked)
    ignored_set = set(ignored)
    dirty = sorted(set(unstaged) | set(staged) | untracked_set | ignored_set)
    try:
        file_states = {
            item: _file_state(
                root,
                item,
                kind=(
                    "ignored"
                    if item in ignored_set
                    else "untracked"
                    if item in untracked_set
                    else "tracked"
                ),
            )
            for item in dirty
        }
    except (OSError, GitScopeError) as exc:
        return {
            "scope_baseline_status": "unavailable",
            "reason": f"cannot fingerprint Git working tree: {exc}",
            "captured_at": _now(),
        }
    return {
        "status": "in_scope",
        "scope_baseline_status": "available",
        "repository_root": str(root),
        "head_sha": head_sha,
        "unstaged_files": sorted(set(unstaged)),
        "staged_files": sorted(set(staged)),
        "untracked_files": sorted(set(untracked)),
        "ignored_files": ignored,
        "excluded_volatile_ignored_paths": excluded_ignored,
        "preexisting_dirty_files": dirty,
        "deleted_files": porcelain["deleted_files"],
        "renamed_files": porcelain["renamed_files"],
        "file_states": file_states,
        "audit_coverage": {
            "tracked_changes": "complete",
            "untracked_non_ignored": "complete",
            "ignored_nonvolatile": "complete",
            "ignored_volatile": "excluded_by_policy",
            "enumeration": "git_directory_pruned_then_nonvolatile_walk",
            "excluded_volatile_ignored_paths": excluded_ignored,
            "forced_ignored_paths": sorted(forced_ignored_paths),
            "forced_ignored_roots": sorted(forced_ignored_roots),
            "volatile_ignored_segments": sorted(VOLATILE_IGNORED_SEGMENTS),
            "volatile_ignored_basenames": sorted(VOLATILE_IGNORED_BASENAMES),
        },
        "case_sensitive": case_sensitive,
        "captured_at": _now(),
    }


def _counter_subset(required: list[str], observed: list[str]) -> bool:
    needed = Counter(required)
    actual = Counter(observed)
    return all(actual[key] >= count for key, count in needed.items())


def baseline_patch_preserved(
    baseline_state: Mapping[str, Any],
    current_state: Mapping[str, Any],
) -> bool:
    """Conservatively prove that every baseline text-diff atom still exists."""

    if baseline_state.get("kind") != "tracked" or current_state.get("kind") != "tracked":
        return False
    baseline_atoms = baseline_state.get("patch_atoms")
    current_atoms = current_state.get("patch_atoms")
    if not isinstance(baseline_atoms, Mapping) or not isinstance(
        current_atoms, Mapping
    ):
        return False
    if not baseline_atoms.get("added") and not baseline_atoms.get("removed"):
        return baseline_state.get("fingerprint") == current_state.get("fingerprint")
    return _counter_subset(
        list(baseline_atoms.get("added") or []),
        list(current_atoms.get("added") or []),
    ) and _counter_subset(
        list(baseline_atoms.get("removed") or []),
        list(current_atoms.get("removed") or []),
    )


def calculate_target_path_diff(
    session: Mapping[str, Any],
    path: str,
) -> dict[str, Any]:
    """Compare one late-authorization target to the bound Git baseline.

    Final scope audits still use :func:`calculate_actual_diff`.  This bounded
    path only proves that one requested target was not written before its late
    authorization, avoiding a content fingerprint for every unrelated dirty
    file in a large repository.
    """

    baseline = session.get("scope_baseline")
    if not isinstance(baseline, Mapping) or baseline.get(
        "scope_baseline_status"
    ) != "available":
        return {
            "status": "unverified",
            "reason": "scope_baseline_unavailable",
            "actual_changed_files": [],
        }
    normalized = normalize_repo_path(path)
    root = Path(str(session["repository_root"])).resolve()
    try:
        head_sha = os.fsdecode(_run_git(root, ["rev-parse", "HEAD"])).strip()
        case_sensitive = _case_sensitive(root)
        if case_sensitive != bool(baseline.get("case_sensitive", True)):
            return {
                "status": "blocked",
                "reason": "git_case_semantics_changed",
                "actual_changed_files": [],
            }
        target_status = _parse_porcelain(
            _run_git(
                root,
                [
                    "status",
                    "--porcelain=v1",
                    "-z",
                    "--untracked-files=all",
                    "--ignored=matching",
                    "--",
                    normalized,
                ],
            )
        )
    except (OSError, GitScopeError) as exc:
        return {
            "status": "blocked",
            "reason": "git_diff_unavailable",
            "detail": str(exc),
            "actual_changed_files": [],
        }
    if head_sha != session.get("baseline_head_sha"):
        return {
            "status": "blocked",
            "reason": "git_head_changed",
            "baseline_head_sha": session.get("baseline_head_sha"),
            "head_sha": head_sha,
            "actual_changed_files": [],
        }

    target_key = _scope_path_key(normalized, case_sensitive=case_sensitive)
    def keys(values: Any) -> set[str]:
        return {
            _scope_path_key(item, case_sensitive=case_sensitive)
            for item in values or []
        }
    dirty_keys = keys(target_status.get("modified_files")) | keys(
        target_status.get("ignored_files")
    )
    target_is_dirty = target_key in dirty_keys
    current_state: dict[str, Any] | None = None
    if target_is_dirty:
        kind = (
            "ignored"
            if target_key in keys(target_status.get("ignored_files"))
            else "untracked"
            if target_key in keys(target_status.get("untracked_files"))
            else "tracked"
        )
        try:
            current_state = _file_state(root, normalized, kind=kind)
        except (OSError, GitScopeError) as exc:
            return {
                "status": "blocked",
                "reason": "git_diff_unavailable",
                "detail": f"cannot fingerprint authorization target: {exc}",
                "actual_changed_files": [],
            }

    matching_baselines = [
        state
        for candidate, state in dict(baseline.get("file_states") or {}).items()
        if _scope_path_key(candidate, case_sensitive=case_sensitive) == target_key
        and isinstance(state, Mapping)
    ]
    if len(matching_baselines) > 1:
        return {
            "status": "blocked",
            "reason": "ambiguous_baseline_path_identity",
            "actual_changed_files": [],
        }
    baseline_state = (
        dict(matching_baselines[0]) if matching_baselines else None
    )
    changed = (baseline_state is None) != (current_state is None)
    if baseline_state is not None and current_state is not None:
        changed = baseline_state.get("fingerprint") != current_state.get(
            "fingerprint"
        )
    preservation: dict[str, bool] = {}
    if changed and baseline_state is not None:
        preservation[normalized] = bool(
            current_state is not None
            and baseline_patch_preserved(baseline_state, current_state)
        )

    actual_changed_files = [normalized] if changed else []
    missing_state = {
        "kind": "missing",
        "entry_kind": "missing",
        "fingerprint": "missing",
        "patch_atoms": {},
    }
    task_changed_file_states = (
        {normalized: current_state or missing_state} if changed else {}
    )
    deleted = target_key in keys(target_status.get("deleted_files"))
    renames = list(target_status.get("renamed_files") or [])
    audit_coverage = dict(baseline.get("audit_coverage") or {})
    audit_coverage["authorization_snapshot"] = "exact_target_path"
    if "ignored_files" not in baseline:
        audit_coverage["ignored_nonvolatile"] = "legacy_baseline_unavailable"
    return {
        "status": "available",
        "head_sha": head_sha,
        "modified_files": [normalized] if target_is_dirty else [],
        "staged_files": (
            [normalized]
            if target_key in keys(target_status.get("staged_files"))
            else []
        ),
        "untracked_files": (
            [normalized]
            if current_state is not None
            and current_state.get("kind") == "untracked"
            else []
        ),
        "ignored_files": (
            [normalized]
            if current_state is not None
            and current_state.get("kind") == "ignored"
            else []
        ),
        "deleted_files": [normalized] if deleted else [],
        "renamed_files": renames,
        "actual_changed_files": actual_changed_files,
        "task_changed_file_states": task_changed_file_states,
        "task_diff_sha256": sha256_value(
            {
                "head_sha": head_sha,
                "actual_changed_files": actual_changed_files,
                "changed_file_states": task_changed_file_states,
                "deleted_files": [normalized] if deleted and changed else [],
                "renamed_files": renames,
            }
        ),
        "repository_dirty_files": [normalized] if target_is_dirty else [],
        "dirty_patch_preservation": preservation,
        "current_file_states": (
            {normalized: current_state} if current_state is not None else {}
        ),
        "audit_coverage": audit_coverage,
        "captured_at": _now(),
    }


def calculate_actual_diff(session: Mapping[str, Any]) -> dict[str, Any]:
    """Calculate task changes by comparing real current Git state to the baseline."""

    baseline = session.get("scope_baseline")
    if not isinstance(baseline, Mapping) or baseline.get(
        "scope_baseline_status"
    ) != "available":
        return {
            "status": "unverified",
            "reason": "scope_baseline_unavailable",
            "actual_changed_files": [],
        }
    current = capture_git_snapshot(
        Path(str(session["repository_root"])),
        scope_contract=session.get("scope_contract"),
        scope_session=session,
    )
    if current.get("scope_baseline_status") != "available":
        return {
            "status": "blocked",
            "reason": "git_diff_unavailable",
            "detail": current.get("reason", ""),
            "actual_changed_files": [],
        }
    if current.get("head_sha") != session.get("baseline_head_sha"):
        return {
            "status": "blocked",
            "reason": "git_head_changed",
            "baseline_head_sha": session.get("baseline_head_sha"),
            "head_sha": current.get("head_sha"),
            "actual_changed_files": [],
        }
    baseline_states = dict(baseline.get("file_states") or {})
    current_states = dict(current.get("file_states") or {})
    legacy_ignored_baseline = "ignored_files" not in baseline
    if legacy_ignored_baseline:
        current_states = {
            path: state
            for path, state in current_states.items()
            if state.get("kind") != "ignored"
        }
    all_paths = sorted(set(baseline_states) | set(current_states))
    task_changed: list[str] = []
    preservation: dict[str, bool] = {}
    for path in all_paths:
        before = baseline_states.get(path)
        after = current_states.get(path)
        if before is None or after is None:
            task_changed.append(path)
            if before is not None:
                preservation[path] = False
            continue
        if before.get("fingerprint") != after.get("fingerprint"):
            task_changed.append(path)
            preservation[path] = baseline_patch_preserved(before, after)
    for rename in current.get("renamed_files") or []:
        for value in (rename.get("old"), rename.get("new")):
            if value and value not in task_changed:
                task_changed.append(value)
    task_changed = sorted(task_changed)
    changed_file_states = {
        path: current_states.get(
            path,
            {
                "kind": "missing",
                "entry_kind": "missing",
                "fingerprint": "missing",
                "patch_atoms": {},
            },
        )
        for path in task_changed
    }
    task_renames = sorted(
        [
            dict(rename)
            for rename in current.get("renamed_files") or []
            if rename.get("old") in task_changed or rename.get("new") in task_changed
        ],
        key=lambda item: (str(item.get("old", "")), str(item.get("new", ""))),
    )
    task_deletions = sorted(
        set(current.get("deleted_files") or []) & set(task_changed)
    )
    task_diff_sha256 = sha256_value(
        {
            "head_sha": current["head_sha"],
            "actual_changed_files": task_changed,
            "changed_file_states": changed_file_states,
            "deleted_files": task_deletions,
            "renamed_files": task_renames,
        }
    )
    audit_coverage = dict(current["audit_coverage"])
    if legacy_ignored_baseline:
        audit_coverage["ignored_nonvolatile"] = "legacy_baseline_unavailable"
    return {
        "status": "available",
        "head_sha": current["head_sha"],
        "modified_files": current["preexisting_dirty_files"],
        "staged_files": current["staged_files"],
        "untracked_files": current["untracked_files"],
        "ignored_files": current["ignored_files"],
        "deleted_files": current["deleted_files"],
        "renamed_files": current["renamed_files"],
        "actual_changed_files": task_changed,
        "task_changed_file_states": changed_file_states,
        "task_diff_sha256": task_diff_sha256,
        "repository_dirty_files": current["preexisting_dirty_files"],
        "dirty_patch_preservation": preservation,
        "current_file_states": current_states,
        "audit_coverage": audit_coverage,
        "captured_at": current["captured_at"],
    }


def session_root(value: Path | None = None) -> Path:
    raw = value or (
        Path(os.environ[SESSION_ROOT_ENV])
        if os.environ.get(SESSION_ROOT_ENV)
        else Path(tempfile.gettempdir()) / "wuyong-scope-sessions"
    )
    return raw.resolve()


def repository_index_root() -> Path:
    """Return the process-independent index root for canonical repositories."""

    root = (
        Path(tempfile.gettempdir()) / "wuyong-scope-repository-index"
    ).resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        root.chmod(0o700)
    except OSError:
        pass
    return root


def _repository_index_path(repository: Path) -> Path:
    repository_key = sha256_value(str(repository.resolve()))
    return repository_index_root() / f"{repository_key}.json"


def _session_path(session_id: str, root: Path | None = None) -> Path:
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        raise GitScopeError("invalid scope_session_id")
    return session_root(root) / f"{session_id}.json"


@contextmanager
def _session_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    deadline = time.monotonic() + SESSION_LOCK_TIMEOUT_SECONDS
    descriptor: int | None = None
    while descriptor is None:
        try:
            descriptor = os.open(
                lock_path,
                os.O_CREAT | os.O_EXCL | os.O_WRONLY,
                0o600,
            )
        except FileExistsError as exc:
            if time.monotonic() >= deadline:
                raise GitScopeError(
                    f"scope session lock timeout: {path.stem}"
                ) from exc
            time.sleep(SESSION_LOCK_POLL_SECONDS)
    try:
        os.write(descriptor, f"{os.getpid()}\n".encode("ascii"))
        yield
    finally:
        os.close(descriptor)
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass


def _validated_session_payload(
    path: Path,
    session_id: str,
    *,
    require_active: bool,
) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GitScopeError(f"scope session unavailable: {session_id}") from exc
    if not isinstance(payload, dict) or payload.get("session_id") != session_id:
        raise GitScopeError("scope session identity mismatch")
    if require_active and payload.get("status") != "active":
        raise GitScopeError("scope session is closed or invalid")
    expected_hash = payload.pop("session_integrity_sha256", None)
    observed_hash = sha256_value(payload)
    payload["session_integrity_sha256"] = expected_hash
    if expected_hash != observed_hash:
        raise GitScopeError("scope session integrity mismatch")
    return payload


def _atomic_write_session(path: Path, session: Mapping[str, Any]) -> None:
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    descriptor: int | None = None
    try:
        descriptor = os.open(
            temporary,
            os.O_CREAT | os.O_EXCL | os.O_WRONLY,
            0o600,
        )
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = None
            handle.write(stable_json_bytes(dict(session)) + b"\n")
            handle.flush()
        os.replace(temporary, path)
    finally:
        if descriptor is not None:
            os.close(descriptor)
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def save_scope_session(
    session: Mapping[str, Any],
    root: Path | None = None,
) -> None:
    path = _session_path(str(session["session_id"]), root)
    with _session_lock(path):
        if path.exists():
            raise GitScopeError("scope session already exists")
        _atomic_write_session(path, session)


def load_scope_session(
    session_id: str,
    root: Path | None = None,
    *,
    require_active: bool = True,
) -> dict[str, Any]:
    path = _session_path(session_id, root)
    return _validated_session_payload(
        path,
        session_id,
        require_active=require_active,
    )


def _with_integrity(session: dict[str, Any]) -> dict[str, Any]:
    session.pop("session_integrity_sha256", None)
    session["session_integrity_sha256"] = sha256_value(session)
    return session


def _repository_index_record(
    path: Path,
    repository: Path,
) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise GitScopeError(
            "canonical repository Scope Session index is invalid"
        ) from exc
    if not isinstance(payload, dict):
        raise GitScopeError(
            "canonical repository Scope Session index is invalid"
        )
    expected_fields = {
        "schema_version",
        "repository_root",
        "session_id",
        "session_root",
        "index_integrity_sha256",
    }
    if set(payload) != expected_fields:
        raise GitScopeError(
            "canonical repository Scope Session index is invalid"
        )
    expected_integrity = payload.pop("index_integrity_sha256", None)
    observed_integrity = sha256_value(payload)
    payload["index_integrity_sha256"] = expected_integrity
    try:
        indexed_repository = Path(
            str(payload.get("repository_root") or "")
        ).resolve()
        indexed_root = Path(
            str(payload.get("session_root") or "")
        ).resolve()
    except (OSError, RuntimeError) as exc:
        raise GitScopeError(
            "canonical repository Scope Session index is invalid"
        ) from exc
    if (
        payload.get("schema_version") != REPOSITORY_INDEX_SCHEMA_VERSION
        or indexed_repository != repository.resolve()
        or not SESSION_ID_PATTERN.fullmatch(
            str(payload.get("session_id") or "")
        )
        or not isinstance(expected_integrity, str)
        or expected_integrity != observed_integrity
    ):
        raise GitScopeError(
            "canonical repository Scope Session index is invalid"
        )
    payload["repository_root"] = str(indexed_repository)
    payload["session_root"] = str(indexed_root)
    return payload


def _indexed_active_scope_session(
    repository: Path,
    index_path: Path,
) -> dict[str, Any] | None:
    record = _repository_index_record(index_path, repository)
    if record is None:
        return None
    session_id = str(record["session_id"])
    indexed_root = Path(str(record["session_root"]))
    indexed_path = _session_path(session_id, indexed_root)
    if not indexed_path.exists():
        index_path.unlink()
        return None
    payload = _validated_session_payload(
        indexed_path,
        session_id,
        require_active=False,
    )
    if (
        payload.get("status") != "active"
        or Path(str(payload.get("repository_root") or "")).resolve()
        != repository.resolve()
    ):
        raise GitScopeError(
            "canonical repository Scope Session index is invalid"
        )
    return payload


def _write_repository_index(
    repository: Path,
    session_id: str,
    root: Path,
) -> None:
    record = {
        "schema_version": REPOSITORY_INDEX_SCHEMA_VERSION,
        "repository_root": str(repository.resolve()),
        "session_id": session_id,
        "session_root": str(root.resolve()),
    }
    record["index_integrity_sha256"] = sha256_value(record)
    _atomic_write_session(
        _repository_index_path(repository),
        record,
    )


def _active_scope_session_for_repository(
    repository: Path,
    root: Path,
) -> dict[str, Any] | None:
    canonical_repository = repository.resolve()
    if not root.exists():
        return None
    for path in sorted(root.glob("*.json")):
        session_id = path.stem
        if not SESSION_ID_PATTERN.fullmatch(session_id):
            continue
        try:
            payload = _validated_session_payload(
                path,
                session_id,
                require_active=False,
            )
        except GitScopeError:
            try:
                untrusted = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if (
                isinstance(untrusted, Mapping)
                and untrusted.get("repository_root")
                and Path(str(untrusted["repository_root"])).resolve()
                == canonical_repository
            ):
                raise GitScopeError(
                    "existing Scope Session for repository is invalid"
                )
            continue
        if (
            payload.get("status") == "active"
            and Path(str(payload.get("repository_root") or "")).resolve()
            == canonical_repository
        ):
            return payload
    return None


def _create_scope_session_record(
    baseline: Mapping[str, Any],
    repository_path: Path,
    contract: Mapping[str, Any],
    root: Path | None,
    *,
    session_id: str | None = None,
    runtime_bindings: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    session_id = session_id or uuid.uuid4().hex
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        raise GitScopeError("invalid preallocated scope_session_id")
    scope_fields = {
        key: contract.get(key)
        for key in (
            "scope_semantics_version",
            "primary_goal",
            "primary_output",
            "acceptance",
            "expected_write_paths",
            "expected_write_roots",
            "no_touch",
            "excluded_write_paths",
            "in_scope",
            "out_of_scope",
            "constraints",
            "assumptions",
            "authorized_dirty_files",
            "authorized_dirty_file_reason",
            "authorized_scope_expansions",
            "resolved_decisions",
            "change_budget",
        )
        if key in contract
    }
    session = {
        "session_id": session_id,
        "status": "active",
        "repository_root": str(repository_path),
        "baseline_head_sha": baseline["head_sha"],
        "baseline_dirty_snapshot_hash": sha256_value(
            {
                "dirty": baseline["preexisting_dirty_files"],
                "states": baseline["file_states"],
            }
        ),
        "baseline_patch_hashes": {
            path: state["fingerprint"]
            for path, state in baseline["file_states"].items()
        },
        "scope_baseline": dict(baseline),
        "scope_contract": scope_fields,
        "scope_contract_sha256": sha256_value(scope_fields),
        "path_authorizations": {},
        "created_at": _now(),
        "created_by_pid": os.getpid(),
    }
    if runtime_bindings:
        session.update(dict(runtime_bindings))
    save_scope_session(_with_integrity(session), root)
    return {
        "status": "in_scope",
        "scope_baseline_status": "available",
        "scope_session_id": session_id,
        "repository_root": str(repository_path),
        "baseline_head_sha": baseline["head_sha"],
        "baseline_dirty_snapshot_hash": session[
            "baseline_dirty_snapshot_hash"
        ],
        "scope_contract_sha256": session["scope_contract_sha256"],
        "preexisting_dirty_files": baseline["preexisting_dirty_files"],
        "captured_at": baseline["captured_at"],
    }


def create_scope_session(
    repository: Path,
    contract: Mapping[str, Any],
    root: Path | None = None,
    *,
    session_id: str | None = None,
    runtime_bindings: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    baseline = capture_git_snapshot(
        repository,
        scope_contract=contract,
    )
    if baseline.get("scope_baseline_status") != "available":
        return {
            "scope_baseline_status": "unavailable",
            "reason": baseline.get("reason", "Git baseline unavailable"),
        }
    repository_path = Path(str(baseline["repository_root"])).resolve()
    resolved_session_root = session_root(root)
    try:
        resolved_session_root.relative_to(repository_path)
    except ValueError:
        pass
    else:
        raise GitScopeError("Scope Session root must be outside the repository")
    repository_index = _repository_index_path(repository_path)
    with _session_lock(repository_index):
        existing = _indexed_active_scope_session(
            repository_path,
            repository_index,
        )
        if existing is None:
            existing = _active_scope_session_for_repository(
                repository_path,
                resolved_session_root,
            )
        if existing is not None:
            if not repository_index.exists():
                _write_repository_index(
                    repository_path,
                    str(existing["session_id"]),
                    resolved_session_root,
                )
            return {
                "status": "blocked",
                "reason": "existing_scope_session_requires_update",
                "scope_session_id": existing["session_id"],
                "repository_root": str(repository_path),
                "scope_contract_sha256": existing.get(
                    "scope_contract_sha256"
                ),
            }
        created = _create_scope_session_record(
            baseline,
            repository_path,
            contract,
            root,
            session_id=session_id,
            runtime_bindings=runtime_bindings,
        )
        try:
            _write_repository_index(
                repository_path,
                str(created["scope_session_id"]),
                resolved_session_root,
            )
        except (GitScopeError, OSError):
            try:
                _session_path(
                    str(created["scope_session_id"]),
                    resolved_session_root,
                ).unlink()
            except FileNotFoundError:
                pass
            raise
        return created


def update_scope_session(session: dict[str, Any], root: Path | None = None) -> None:
    session_id = str(session["session_id"])
    expected_integrity = session.get("session_integrity_sha256")
    if not isinstance(expected_integrity, str) or len(expected_integrity) != 64:
        raise GitScopeError("scope session update requires prior integrity hash")
    path = _session_path(session_id, root)
    with _session_lock(path):
        current = _validated_session_payload(
            path,
            session_id,
            require_active=True,
        )
        if current.get("session_integrity_sha256") != expected_integrity:
            raise GitScopeError("scope session concurrent update detected")
        updated = _with_integrity(dict(session))
        _atomic_write_session(path, updated)
        session.clear()
        session.update(updated)


def close_scope_session(session: dict[str, Any], root: Path | None = None) -> None:
    session_id = str(session["session_id"])
    expected_integrity = session.get("session_integrity_sha256")
    if not isinstance(expected_integrity, str) or len(expected_integrity) != 64:
        raise GitScopeError("scope session close requires prior integrity hash")
    path = _session_path(session_id, root)
    with _session_lock(path):
        current = _validated_session_payload(
            path,
            session_id,
            require_active=True,
        )
        if current.get("session_integrity_sha256") != expected_integrity:
            raise GitScopeError("scope session concurrent close detected")
        path.unlink()
    repository = Path(str(session["repository_root"])).resolve()
    repository_index = _repository_index_path(repository)
    with _session_lock(repository_index):
        record = _repository_index_record(
            repository_index,
            repository,
        )
        if (
            record is not None
            and record.get("session_id") == session_id
            and Path(str(record.get("session_root"))).resolve()
            == session_root(root)
        ):
            repository_index.unlink()
    session["status"] = "closed"
    session["closed_at"] = _now()
    try:
        path.parent.rmdir()
    except OSError:
        pass
