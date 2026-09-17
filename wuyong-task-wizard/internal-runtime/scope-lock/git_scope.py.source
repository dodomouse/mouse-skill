#!/usr/bin/env python3
"""Deterministic workspace baseline and final-diff support for Scope Guard.

Git worktrees use Git-native evidence.  Ordinary directories use a recursive
content snapshot with the same scope-classification contract.  The runtime
records the workspace as it exists when a task starts; preexisting state is
evidence, not an authorization failure.  Sessions are independent per task.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import tempfile
import time
from typing import Any, Iterator, Mapping
import unicodedata
import uuid
import warnings


SESSION_SCHEMA_VERSION = 5
VERIFIED_COMPLETION_RECORD_SCHEMA = "wuyong-verified-scope-completion/v1"
VERIFICATION_THEN_SCOPE_CLOSE_PROTOCOL = "verification_then_scope_close/v1"
LOCK_TIMEOUT_SECONDS = 5.0
DEFAULT_ACTIVE_WRITE_LEASE_SECONDS = 300
MIN_ACTIVE_WRITE_LEASE_SECONDS = 1
MAX_ACTIVE_WRITE_LEASE_SECONDS = 3600
HEX = set("0123456789abcdef")
VOLATILE_PARTS = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".coverage",
    "coverage",
    "coverage_html",
    "node_modules",
    "dist",
    "build",
    "codex_artifact",
    "codex_context",
    "tmp",
    "temp",
    "volatile",
}
WORKSPACE_MODES = {"git", "filesystem"}
VCS_METADATA_PARTS = {".git", ".hg", ".svn"}
FILESYSTEM_RUNTIME_PARTS = {"codex_artifact", "codex_context"}


class GitScopeError(ValueError):
    """Raised when Git/session evidence cannot be safely interpreted."""


class ScopeSessionUnavailableError(GitScopeError):
    """Raised only when persisted Scope Session bytes cannot be read."""


_ACTIVE_PROFILE: ContextVar[dict[str, Any] | None] = ContextVar(
    "scope_runtime_profile", default=None
)


@contextmanager
def runtime_profile() -> Iterator[dict[str, Any]]:
    """Collect request-local counters without changing production output."""

    profile: dict[str, Any] = {
        "git_process_count": 0,
        "git_commands": {},
        "filesystem_walk_count": 0,
        "special_node_walk_count": 0,
        "full_observation_count": 0,
        "ignored_enumeration_count": 0,
        "files_scanned": 0,
        "files_hashed": 0,
        "sha256_file_count": 0,
        "bytes_processed": 0,
        "phase_ms": {},
    }
    token = _ACTIVE_PROFILE.set(profile)
    try:
        yield profile
    finally:
        _ACTIVE_PROFILE.reset(token)


def _profile_increment(field: str, amount: int = 1) -> None:
    profile = _ACTIVE_PROFILE.get()
    if profile is not None:
        profile[field] = int(profile.get(field, 0)) + amount


@contextmanager
def _profile_phase(name: str) -> Iterator[None]:
    profile = _ACTIVE_PROFILE.get()
    if profile is None:
        yield
        return
    started = time.perf_counter_ns()
    try:
        yield
    finally:
        elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
        phases = profile.setdefault("phase_ms", {})
        phases[name] = float(phases.get(name, 0.0)) + elapsed_ms


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_utc(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _lease_seconds(value: Any) -> int:
    if value in (None, ""):
        return DEFAULT_ACTIVE_WRITE_LEASE_SECONDS
    if isinstance(value, bool):
        raise GitScopeError("active write lease seconds must be an integer")
    try:
        seconds = int(value)
    except (TypeError, ValueError) as exc:
        raise GitScopeError("active write lease seconds must be an integer") from exc
    if not MIN_ACTIVE_WRITE_LEASE_SECONDS <= seconds <= MAX_ACTIVE_WRITE_LEASE_SECONDS:
        raise GitScopeError(
            f"active write lease seconds must be between {MIN_ACTIVE_WRITE_LEASE_SECONDS} "
            f"and {MAX_ACTIVE_WRITE_LEASE_SECONDS}"
        )
    return seconds


def _owner_identity(session_id: str, value: Any) -> str:
    owner = str(value or f"scope-session:{session_id}").strip()
    if not owner or len(owner) > 256 or any(character in owner for character in "\r\n\x00"):
        raise GitScopeError("active write owner identity is invalid")
    return owner


def _live_active_write_leases(
    session: Mapping[str, Any],
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    if session.get("status") != "active":
        return []
    current_time = now or _utc_now()
    live: list[dict[str, Any]] = []
    for raw in session.get("active_write_leases") or []:
        if not isinstance(raw, Mapping):
            continue
        owner = str(raw.get("owner_identity") or "").strip()
        expires_at = _parse_utc(raw.get("expires_at"))
        if not owner or expires_at is None or expires_at <= current_time:
            continue
        try:
            paths = sorted(
                set(normalize_repo_path(item) for item in raw.get("write_paths") or [])
            )
        except GitScopeError:
            continue
        if not paths:
            continue
        live.append(
            {
                "owner_identity": owner,
                "write_paths": paths,
                "acquired_at": str(raw.get("acquired_at") or raw.get("updated_at") or ""),
                "updated_at": str(raw.get("updated_at") or ""),
                "expires_at": expires_at.isoformat().replace("+00:00", "Z"),
            }
        )
    return live


def _set_active_write_leases(session: dict[str, Any], leases: list[dict[str, Any]]) -> None:
    session["active_write_leases"] = leases
    session["active_write_paths"] = sorted(
        {
            path
            for lease in leases
            for path in lease.get("write_paths") or []
        }
    )


def _prune_active_write_leases(
    session: dict[str, Any],
    *,
    now: datetime | None = None,
) -> bool:
    live = _live_active_write_leases(session, now=now)
    before = session.get("active_write_leases") or []
    legacy_paths = session.get("active_write_paths") or []
    changed = live != before or (bool(legacy_paths) and not live)
    _set_active_write_leases(session, live)
    return changed


def stable_json_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_value(value: Any) -> str:
    return hashlib.sha256(stable_json_bytes(value)).hexdigest()


def _verified_completion_record(
    material: Mapping[str, Any], *, closed_at: str
) -> dict[str, str]:
    required = {
        "scope_session_id",
        "scope_contract_sha256",
        "repository_identity_sha256",
        "task_kernel_sha256",
        "final_task_diff_sha256",
        "verification_context_sha256",
        "gate_result_sha256",
        "acceptance_result_sha256",
        "preclose_receipt_sha256",
    }
    if set(material) != required:
        raise GitScopeError("verified completion material fields are invalid")
    record = {
        "schema_version": VERIFIED_COMPLETION_RECORD_SCHEMA,
        "completion_protocol": VERIFICATION_THEN_SCOPE_CLOSE_PROTOCOL,
        **{key: str(material.get(key) or "").strip() for key in sorted(required)},
        "closed_at": closed_at,
    }
    record["record_sha256"] = sha256_value(record)
    _validate_verified_completion_record(record)
    return record


def _validate_verified_completion_record(record: Mapping[str, Any]) -> None:
    required = {
        "schema_version",
        "completion_protocol",
        "scope_session_id",
        "scope_contract_sha256",
        "repository_identity_sha256",
        "task_kernel_sha256",
        "final_task_diff_sha256",
        "verification_context_sha256",
        "gate_result_sha256",
        "acceptance_result_sha256",
        "preclose_receipt_sha256",
        "closed_at",
        "record_sha256",
    }
    if set(record) != required:
        raise GitScopeError("verified completion record fields are invalid")
    if record.get("schema_version") != VERIFIED_COMPLETION_RECORD_SCHEMA:
        raise GitScopeError("verified completion record schema is invalid")
    if record.get("completion_protocol") != VERIFICATION_THEN_SCOPE_CLOSE_PROTOCOL:
        raise GitScopeError("verified completion protocol is invalid")
    if not re.fullmatch(r"[0-9a-f]{32}", str(record.get("scope_session_id") or "")):
        raise GitScopeError("verified completion Scope session is invalid")
    for field in (
        "scope_contract_sha256",
        "repository_identity_sha256",
        "final_task_diff_sha256",
        "verification_context_sha256",
        "gate_result_sha256",
        "acceptance_result_sha256",
        "preclose_receipt_sha256",
        "record_sha256",
    ):
        if not re.fullmatch(r"[0-9a-f]{64}", str(record.get(field) or "")):
            raise GitScopeError(f"verified completion {field} is invalid")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", str(record.get("task_kernel_sha256") or "")):
        raise GitScopeError("verified completion task kernel is invalid")
    if _parse_utc(record.get("closed_at")) is None:
        raise GitScopeError("verified completion timestamp is invalid")
    material = dict(record)
    digest = str(material.pop("record_sha256"))
    if digest != sha256_value(material):
        raise GitScopeError("verified completion record digest mismatch")


def _profile_git_process(args: list[str]) -> None:
    profile = _ACTIVE_PROFILE.get()
    if profile is not None:
        profile["git_process_count"] += 1
        command = "git " + " ".join(args[:2])
        commands = profile["git_commands"]
        commands[command] = int(commands.get(command, 0)) + 1


def _execute_git(
    root: Path, args: list[str]
) -> subprocess.CompletedProcess[bytes]:
    _profile_git_process(args)
    return subprocess.run(
        ["git", "-C", str(root), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        shell=False,
        check=False,
    )


def _run_git(root: Path, args: list[str], *, check: bool = True) -> bytes:
    completed = _execute_git(root, args)
    if check and completed.returncode != 0:
        detail = completed.stderr.decode("utf-8", "replace").strip()
        raise GitScopeError(detail or f"git {' '.join(args)} failed")
    return completed.stdout


def repository_root(path: Path) -> Path:
    candidate = path.expanduser().resolve(strict=True)
    raw = _run_git(candidate, ["rev-parse", "--show-toplevel"])
    return Path(raw.decode("utf-8", "surrogateescape").strip()).resolve(strict=True)


def filesystem_root(path: Path) -> Path:
    candidate = path.expanduser().resolve(strict=True)
    if not candidate.is_dir():
        raise GitScopeError("workspace root must be an existing directory")
    return candidate


def _has_ancestor_git_metadata(path: Path) -> bool:
    for candidate in (path, *path.parents):
        marker = candidate / ".git"
        if marker.exists() or marker.is_symlink():
            return True
    return False


def _git_head_is_unborn(
    root: Path, *, head_verification_already_failed: bool = False
) -> bool:
    if not head_verification_already_failed:
        head_result = _execute_git(root, ["rev-parse", "--verify", "HEAD"])
        if head_result.returncode == 0:
            return False
    reference_result = _execute_git(
        root, ["symbolic-ref", "-q", "HEAD"]
    )
    reference = reference_result.stdout.decode(
        "utf-8", "surrogateescape"
    ).strip()
    if reference_result.returncode != 0 or not reference.startswith("refs/heads/"):
        return False
    ref_result = _execute_git(
        root, ["show-ref", "--verify", "--quiet", reference]
    )
    return ref_result.returncode == 1


def workspace_root(
    path: Path, *, required_mode: str = ""
) -> tuple[Path, str]:
    """Resolve a Git worktree when available, otherwise keep the exact directory."""

    mode = str(required_mode or "").strip()
    if mode and mode not in WORKSPACE_MODES:
        raise GitScopeError("workspace mode is invalid")
    candidate = filesystem_root(path)
    if mode == "filesystem":
        return candidate, mode
    if mode == "git":
        return repository_root(candidate), mode
    try:
        root, _head, _branch = _repository_head_and_branch(candidate)
        return root, "git"
    except (OSError, GitScopeError, UnicodeError) as exc:
        try:
            root = repository_root(candidate)
        except (OSError, GitScopeError, UnicodeError):
            if not _has_ancestor_git_metadata(candidate):
                return candidate, "filesystem"
            raise GitScopeError(
                "Git workspace metadata exists but its root cannot be verified"
            ) from exc
    return (
        (root, "filesystem")
        if _git_head_is_unborn(root, head_verification_already_failed=True)
        else (root, "git")
    )


def normalize_repo_path(value: Any, *, allow_directory: bool = False) -> str:
    if not isinstance(value, str) or not value.strip():
        raise GitScopeError("path must be a non-empty repository-relative string")
    raw = unicodedata.normalize("NFC", value.strip()).replace("\\", "/")
    if "\x00" in raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise GitScopeError("path must be normalized and repository-relative")
    if "://" in raw:
        raise GitScopeError("path must not be URI-like")
    directory = raw.endswith("/")
    parts = PurePosixPath(raw.rstrip("/")).parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise GitScopeError("path escapes repository root")
    normalized = "/".join(parts)
    if directory and allow_directory:
        return normalized + "/"
    return normalized


def _decode_nul(raw: bytes) -> list[str]:
    return [
        unicodedata.normalize("NFC", part.decode("utf-8", "surrogateescape"))
        for part in raw.split(b"\0")
        if part
    ]


def repository_case_sensitive(path: Path, *, root_is_verified: bool = False) -> bool:
    root = path if root_is_verified else repository_root(path)
    value = _run_git(root, ["config", "--bool", "core.ignorecase"], check=False)
    text = value.decode("ascii", "replace").strip().lower()
    if text in {"true", "yes", "on", "1"}:
        return False
    if text in {"false", "no", "off", "0"}:
        return True
    return os.name != "nt"


def filesystem_case_sensitive(path: Path) -> bool:
    root = filesystem_root(path)
    try:
        for child in root.iterdir():
            swapped = child.name.swapcase()
            if swapped == child.name:
                continue
            alternate = child.with_name(swapped)
            if alternate.exists() or alternate.is_symlink():
                try:
                    child_stat = child.lstat()
                    alternate_stat = alternate.lstat()
                    if (
                        child_stat.st_dev,
                        child_stat.st_ino,
                    ) == (
                        alternate_stat.st_dev,
                        alternate_stat.st_ino,
                    ):
                        return False
                except OSError:
                    return False
            return True
    except OSError as exc:
        raise GitScopeError(f"workspace case-sensitivity probe failed: {exc}") from exc
    # Case sensitivity belongs to the concrete volume, not the host OS.  When
    # no existing entry can prove it, use the conservative insensitive
    # semantics so a case-variant cannot bypass a boundary.
    return False


def workspace_case_sensitive(path: Path, workspace_mode: str) -> bool:
    if workspace_mode == "git":
        return repository_case_sensitive(path, root_is_verified=True)
    if workspace_mode == "filesystem":
        return filesystem_case_sensitive(path)
    raise GitScopeError("workspace mode is invalid")


def _head_and_branch(root: Path) -> tuple[str, str]:
    raw = _run_git(root, ["rev-parse", "HEAD", "--symbolic-full-name", "HEAD"])
    lines = raw.decode("utf-8", "surrogateescape").splitlines()
    if not lines or len(lines[0]) != 40 or any(character not in HEX for character in lines[0]):
        raise GitScopeError("Git HEAD is invalid")
    reference = lines[1].strip() if len(lines) > 1 else ""
    branch = reference.removeprefix("refs/heads/") if reference.startswith("refs/heads/") else ""
    return lines[0], branch


def _repository_head_and_branch(path: Path) -> tuple[Path, str, str]:
    raw = _run_git(
        path,
        ["rev-parse", "--show-toplevel", "HEAD", "--symbolic-full-name", "HEAD"],
    )
    lines = raw.decode("utf-8", "surrogateescape").splitlines()
    if len(lines) < 3:
        raise GitScopeError("Git workspace identity is invalid")
    root = Path(lines[0]).resolve(strict=True)
    head = lines[1]
    if len(head) != 40 or any(character not in HEX for character in head):
        raise GitScopeError("Git HEAD is invalid")
    reference = lines[2].strip()
    branch = reference.removeprefix("refs/heads/") if reference.startswith("refs/heads/") else ""
    return root, head, branch


def _status_records(root: Path) -> tuple[dict[str, str], list[dict[str, str]]]:
    raw = _run_git(
        root,
        ["status", "--porcelain=v1", "-z", "--untracked-files=all"],
    )
    tokens = raw.split(b"\0")
    kinds: dict[str, str] = {}
    renames: list[dict[str, str]] = []
    index = 0
    while index < len(tokens):
        token = tokens[index]
        index += 1
        if not token:
            continue
        if len(token) < 4:
            raise GitScopeError("invalid git porcelain record")
        xy = token[:2].decode("ascii", "replace")
        path = normalize_repo_path(token[3:].decode("utf-8", "surrogateescape"))
        if xy == "??":
            kinds[path] = "untracked"
            continue
        if "R" in xy or "C" in xy:
            if index >= len(tokens) or not tokens[index]:
                raise GitScopeError("invalid git rename record")
            source = normalize_repo_path(
                tokens[index].decode("utf-8", "surrogateescape")
            )
            index += 1
            kinds[source] = "renamed_source"
            kinds[path] = "renamed_target"
            renames.append({"from": source, "to": path})
            continue
        if "D" in xy:
            kinds[path] = "deleted"
        elif xy[0] != " ":
            kinds[path] = "staged"
        else:
            kinds[path] = "unstaged"
    _profile_increment("files_scanned", len(kinds))
    return kinds, renames


def _is_volatile_ignored_path(path: str) -> bool:
    parts = {part.casefold() for part in PurePosixPath(path).parts}
    name = PurePosixPath(path).name.casefold()
    return bool(parts & {part.casefold() for part in VOLATILE_PARTS}) or name.endswith(
        (".pyc", ".pyo", ".tmp", ".cache")
    )


def _ignored_paths(
    root: Path,
    hard_boundaries: list[str],
) -> tuple[list[str], list[str], list[str]]:
    """Enumerate relevant ignored evidence while pruning volatile trees in Git.

    The primary query retains nonvolatile task-start ignored evidence.  Known
    cache/build/context trees are excluded at the Git pathspec layer, not after
    materializing every file.  Explicit hard boundaries receive one bounded
    targeted query so ignored content below ``no_touch`` can never escape.
    """

    _profile_increment("ignored_enumeration_count")
    exclusions: list[str] = []
    for part in sorted(VOLATILE_PARTS):
        exclusions.extend(
            (
                f":(exclude,glob){part}/**",
                f":(exclude,glob)**/{part}/**",
            )
        )
    exclusions.extend(
        (
            ":(exclude,glob)**/*.pyc",
            ":(exclude,glob)**/*.pyo",
            ":(exclude,glob)**/*.tmp",
            ":(exclude,glob)**/*.cache",
        )
    )
    raw = _run_git(
        root,
        [
            "ls-files",
            "--others",
            "--ignored",
            "--exclude-standard",
            "-z",
            "--",
            ".",
            *exclusions,
        ],
    )
    included: list[str] = []
    for raw_path in _decode_nul(raw):
        path = normalize_repo_path(raw_path)
        included.append(path)
    boundary_paths: list[str] = []
    if hard_boundaries:
        _profile_increment("ignored_enumeration_count")
        pathspecs = sorted(
            {
                item
                for pattern in hard_boundaries
                for item in (pattern, f"{pattern}/**")
            }
        )
        boundary_raw = _run_git(
            root,
            [
                "ls-files",
                "--others",
                "--ignored",
                "--exclude-standard",
                "-z",
                "--",
                *pathspecs,
            ],
        )
        boundary_paths = [normalize_repo_path(item) for item in _decode_nul(boundary_raw)]
    boundary_volatile = [item for item in boundary_paths if _is_volatile_ignored_path(item)]
    included = sorted(set(included) | set(boundary_paths))
    # Root markers preserve useful diagnostics without walking or hashing the
    # contents of managed/cache trees.
    volatile_roots = sorted(
        part
        for part in VOLATILE_PARTS
        if (root / part).exists() and part not in {"tmp", "temp"}
    )
    result = included, volatile_roots, sorted(set(boundary_volatile))
    _profile_increment("files_scanned", len(included) + len(boundary_paths))
    return result


def _hard_boundary_patterns(scope_contract: Mapping[str, Any] | None) -> list[str]:
    if not isinstance(scope_contract, Mapping):
        return []
    result: list[str] = []
    kernel = scope_contract.get("task_scope_kernel")
    canonical_no_touch = (
        kernel.get("explicit_no_touch")
        if isinstance(kernel, Mapping)
        else scope_contract.get("no_touch")
    )
    for raw in (canonical_no_touch or [], scope_contract.get("excluded_write_paths") or []):
        if not isinstance(raw, list):
            continue
        for item in raw:
            try:
                result.append(
                    normalize_repo_path(item, allow_directory=True).rstrip("/")
                )
            except GitScopeError:
                continue
    return sorted(set(result))


def _matches_hard_boundary(
    path: str, patterns: list[str], *, case_sensitive: bool
) -> bool:
    normalized = unicodedata.normalize("NFC", path).rstrip("/")
    path_key = normalized if case_sensitive else normalized.casefold()
    for pattern in patterns:
        target = pattern if case_sensitive else pattern.casefold()
        if path_key == target or path_key.startswith(target + "/"):
            return True
    return False


def _link_kind(absolute: Path) -> str | None:
    """Return a portable link kind without following Windows reparse points."""

    if absolute.is_symlink():
        return "symlink"
    is_junction = getattr(absolute, "is_junction", None)
    if callable(is_junction) and is_junction():
        return "junction"
    try:
        attributes = int(getattr(absolute.lstat(), "st_file_attributes", 0))
    except (FileNotFoundError, OSError):
        return None
    reparse_flag = int(getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    if reparse_flag and attributes & reparse_flag:
        return "reparse"
    return None


def _absolute_file_state(
    absolute: Path, *, kind: str, include_mode: bool = False
) -> dict[str, Any]:
    state: dict[str, Any] = {"kind": kind}
    link_kind = _link_kind(absolute)
    if include_mode and (absolute.exists() or link_kind is not None):
        state["mode"] = absolute.lstat().st_mode & 0o7777
    if not absolute.exists() and link_kind is None:
        state.update({"state": "missing", "size": 0, "fingerprint": "missing"})
        return state
    if link_kind in {"symlink", "junction"}:
        try:
            target = os.readlink(absolute)
        except OSError as exc:
            raise GitScopeError(
                "workspace link target cannot be verified: " + str(absolute)
            ) from exc
        state.update(
            {
                "state": "symlink",
                "size": len(target.encode("utf-8", "surrogateescape")),
                "fingerprint": f"{link_kind}:" + hashlib.sha256(
                    target.encode("utf-8", "surrogateescape")
                ).hexdigest(),
            }
        )
        return state
    if link_kind == "reparse":
        raise GitScopeError(
            "workspace contains an unsupported reparse point: " + str(absolute)
        )
    if absolute.is_dir():
        state.update({"state": "directory", "size": 0, "fingerprint": "directory"})
        return state
    if not absolute.is_file():
        raise GitScopeError(
            "workspace contains an unsupported special node: " + str(absolute)
        )
    digest = hashlib.sha256()
    size = 0
    with absolute.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            size += len(chunk)
            digest.update(chunk)
    _profile_increment("files_hashed")
    _profile_increment("sha256_file_count")
    _profile_increment("bytes_processed", size)
    state.update({"state": "file", "size": size, "fingerprint": digest.hexdigest()})
    return state


def _file_state(root: Path, path: str, *, kind: str) -> dict[str, Any]:
    normalized = normalize_repo_path(path)
    canonical_root = root.resolve(strict=True)
    absolute = canonical_root.joinpath(*PurePosixPath(normalized).parts)
    try:
        absolute.parent.resolve(strict=False).relative_to(canonical_root)
    except ValueError as exc:
        raise GitScopeError("path escapes repository root") from exc
    return _absolute_file_state(absolute, kind=kind)


def _filesystem_audit_path(root: Path, absolute: Path) -> str:
    raw = absolute.relative_to(root).as_posix()
    normalized = normalize_repo_path(raw, allow_directory=False)
    if unicodedata.normalize("NFC", raw) != normalized:
        raise GitScopeError(
            "filesystem path cannot be represented unambiguously: " + repr(raw)
        )
    return normalized


def _workspace_path_parts(path: str, *, case_sensitive: bool) -> set[str]:
    return {
        part if case_sensitive else part.casefold()
        for part in PurePosixPath(path).parts
    }


def _workspace_top_level_is_runtime(
    path: str, *, case_sensitive: bool
) -> bool:
    first = PurePosixPath(path).parts[0]
    key = first if case_sensitive else first.casefold()
    return key in FILESYSTEM_RUNTIME_PARTS


def _record_filesystem_state(
    states: dict[str, dict[str, Any]], relative: str, absolute: Path
) -> None:
    if relative in states:
        raise GitScopeError(
            "filesystem paths collide after canonical normalization: " + relative
        )
    states[relative] = _absolute_file_state(
        absolute, kind="filesystem", include_mode=True
    )


def _assert_git_hard_boundaries_have_no_special_nodes(
    root: Path,
    *,
    hard_boundaries: list[str],
    case_sensitive: bool,
) -> None:
    """Physically inspect only protected paths that Git cannot fully enumerate."""

    stack: list[Path] = []
    for boundary in hard_boundaries:
        boundary_parts = PurePosixPath(boundary).parts
        keys = {
            part if case_sensitive else part.casefold()
            for part in boundary_parts
        }
        if keys & VCS_METADATA_PARTS:
            raise GitScopeError(
                "Git hard boundary intersects excluded VCS metadata: "
                + boundary
            )
        absolute = root
        for index, part in enumerate(boundary_parts):
            absolute = absolute / part
            try:
                entry_mode = absolute.lstat().st_mode
            except FileNotFoundError:
                break
            except OSError as exc:
                raise GitScopeError(
                    "workspace node type cannot be verified: " + boundary
                ) from exc
            link_kind = _link_kind(absolute)
            if stat.S_ISLNK(entry_mode) or link_kind in {"symlink", "junction"}:
                break
            if link_kind == "reparse":
                raise GitScopeError(
                    "workspace contains an unsupported reparse point: "
                    + _filesystem_audit_path(root, absolute)
                )
            if not stat.S_ISDIR(entry_mode):
                if not stat.S_ISREG(entry_mode):
                    raise GitScopeError(
                        "workspace contains an unsupported special node: "
                        + _filesystem_audit_path(root, absolute)
                    )
                break
            if index == len(boundary_parts) - 1:
                stack.append(absolute)
    if stack:
        _profile_increment("special_node_walk_count")
    while stack:
        directory = stack.pop()
        with os.scandir(directory) as stream:
            entries = sorted(
                stream,
                key=lambda item: unicodedata.normalize("NFC", item.name),
            )
        for entry in entries:
            absolute = Path(entry.path)
            relative = _filesystem_audit_path(root, absolute)
            try:
                entry_mode = entry.stat(follow_symlinks=False).st_mode
            except OSError as exc:
                raise GitScopeError(
                    "workspace node type cannot be verified: " + relative
                ) from exc
            link_kind = _link_kind(absolute)
            if stat.S_ISLNK(entry_mode) or link_kind in {"symlink", "junction"}:
                continue
            if link_kind == "reparse":
                raise GitScopeError(
                    "workspace contains an unsupported reparse point: " + relative
                )
            if stat.S_ISREG(entry_mode):
                continue
            if stat.S_ISDIR(entry_mode):
                parts = _workspace_path_parts(
                    relative, case_sensitive=case_sensitive
                )
                if parts & VCS_METADATA_PARTS:
                    raise GitScopeError(
                        "Git hard boundary intersects excluded VCS metadata: "
                        + relative
                    )
                stack.append(absolute)
                continue
            raise GitScopeError(
                "workspace contains an unsupported special node: " + relative
            )


def _boundary_intersects(
    path: str, patterns: list[str], *, case_sensitive: bool
) -> bool:
    normalized = unicodedata.normalize("NFC", path).rstrip("/")
    path_key = normalized if case_sensitive else normalized.casefold()
    for pattern in patterns:
        target = pattern if case_sensitive else pattern.casefold()
        if (
            path_key == target
            or path_key.startswith(target + "/")
            or target.startswith(path_key + "/")
        ):
            return True
    return False


def _filesystem_snapshot(
    root: Path,
    *,
    scope_contract: Mapping[str, Any] | None,
    case_sensitive: bool | None,
) -> dict[str, Any]:
    observed_case_sensitive = (
        filesystem_case_sensitive(root)
        if case_sensitive is None
        else case_sensitive
    )
    hard_boundaries = _hard_boundary_patterns(scope_contract)
    states: dict[str, dict[str, Any]] = {}
    excluded: set[str] = set()
    stack = [root]
    _profile_increment("filesystem_walk_count")
    while stack:
        directory = stack.pop()
        with os.scandir(directory) as stream:
            entries = sorted(stream, key=lambda item: unicodedata.normalize("NFC", item.name))
        for entry in entries:
            absolute = Path(entry.path)
            relative = _filesystem_audit_path(root, absolute)
            link_kind = _link_kind(absolute)
            if link_kind in {"symlink", "junction"}:
                _record_filesystem_state(states, relative, absolute)
                continue
            if link_kind == "reparse":
                raise GitScopeError(
                    "workspace contains an unsupported reparse point: " + relative
                )
            if entry.is_dir(follow_symlinks=False):
                parts = _workspace_path_parts(
                    relative, case_sensitive=observed_case_sensitive
                )
                metadata = bool(parts & VCS_METADATA_PARTS)
                boundary_intersects = _boundary_intersects(
                    relative,
                    hard_boundaries,
                    case_sensitive=observed_case_sensitive,
                )
                if metadata:
                    if boundary_intersects:
                        raise GitScopeError(
                            "filesystem hard boundary intersects excluded VCS metadata: "
                            + relative
                        )
                    excluded.add(relative)
                    continue
                runtime_metadata = _workspace_top_level_is_runtime(
                    relative, case_sensitive=observed_case_sensitive
                )
                if runtime_metadata and not boundary_intersects:
                    excluded.add(relative)
                    continue
                _record_filesystem_state(states, relative, absolute)
                stack.append(absolute)
                continue
            _record_filesystem_state(states, relative, absolute)
    _profile_increment("files_scanned", len(states))
    return {
        "status": "in_scope",
        "scope_baseline_status": "available",
        "workspace_mode": "filesystem",
        "repository_root": str(root),
        "head_sha": "",
        "branch": "",
        "unstaged_files": [],
        "staged_files": [],
        "untracked_files": [],
        "ignored_files": [],
        "excluded_volatile_ignored_paths": sorted(excluded),
        "hard_boundary_volatile_ignored_paths": [],
        "preexisting_dirty_files": [],
        "deleted_files": [],
        "renamed_files": [],
        "workspace_files": sorted(states),
        "file_states": {key: states[key] for key in sorted(states)},
        "audit_coverage": {
            "filesystem_snapshot": True,
            "content_fingerprint": True,
            "mode": True,
            "directory_state": True,
            "symlink": True,
            "all_non_runtime_files": True,
            "runtime_metadata_excluded": True,
            "vcs_metadata_excluded": True,
            "volatile_ignored_excluded": False,
            "git_status": False,
            "head": False,
            "branch": False,
            "rename": False,
        },
        "case_sensitive": observed_case_sensitive,
        "captured_at": _now(),
    }


def _legacy_tracked_state_changed(
    root: Path,
    path: str,
    baseline_state: Mapping[str, Any],
    baseline_head: str,
) -> bool:
    expected = str(baseline_state.get("legacy_patch_fingerprint") or "")
    if not expected:
        raise GitScopeError("legacy tracked baseline fingerprint is missing")
    patch = _run_git(
        root,
        ["diff", "--no-ext-diff", "--binary", baseline_head, "--", path],
    )
    return hashlib.sha256(patch).hexdigest() != expected


def capture_git_snapshot(
    path: Path,
    *,
    scope_contract: Mapping[str, Any] | None = None,
    scope_session: Mapping[str, Any] | None = None,
    root_is_verified: bool = False,
    case_sensitive: bool | None = None,
    workspace_mode: str = "",
) -> dict[str, Any]:
    del scope_session
    with _profile_phase("workspace_observation"):
        _profile_increment("full_observation_count")
        try:
            requested_mode = str(workspace_mode or "").strip()
            if requested_mode and requested_mode not in WORKSPACE_MODES:
                raise GitScopeError("workspace mode is invalid")
            if requested_mode == "filesystem":
                root = filesystem_root(path)
                return _filesystem_snapshot(
                    root,
                    scope_contract=scope_contract,
                    case_sensitive=case_sensitive,
                )
            discovered_root: Path | None = None
            if not requested_mode:
                discovered_root, requested_mode = workspace_root(path)
            if requested_mode == "filesystem":
                root = filesystem_root(path)
                return _filesystem_snapshot(
                    root,
                    scope_contract=scope_contract,
                    case_sensitive=case_sensitive,
                )
            if root_is_verified:
                root = path.resolve(strict=True)
            else:
                root = discovered_root or repository_root(path)
            head, branch = _head_and_branch(root)
            kinds, renames = _status_records(root)
            observed_case_sensitive = (
                repository_case_sensitive(root, root_is_verified=True)
                if case_sensitive is None
                else case_sensitive
            )
            hard_boundaries = _hard_boundary_patterns(scope_contract)
            _assert_git_hard_boundaries_have_no_special_nodes(
                root,
                hard_boundaries=hard_boundaries,
                case_sensitive=observed_case_sensitive,
            )
            ignored, volatile, boundary_volatile_raw = _ignored_paths(
                root, hard_boundaries
            )
            boundary_volatile = set(boundary_volatile_raw)
            for item in ignored:
                kinds.setdefault(item, "ignored")
            states = {
                item: _file_state(root, item, kind=kind)
                for item, kind in sorted(kinds.items())
            }
        except (OSError, GitScopeError, UnicodeError) as exc:
            return {
                "status": "unverified",
                "scope_baseline_status": "unavailable",
                "reason": "scope_baseline_unavailable",
                "detail": str(exc),
            }
    return {
        "status": "in_scope",
        "scope_baseline_status": "available",
        "workspace_mode": "git",
        "repository_root": str(root),
        "head_sha": head,
        "branch": branch,
        "unstaged_files": sorted(p for p, k in kinds.items() if k == "unstaged"),
        "staged_files": sorted(p for p, k in kinds.items() if k == "staged"),
        "untracked_files": sorted(p for p, k in kinds.items() if k == "untracked"),
        "ignored_files": ignored,
        "excluded_volatile_ignored_paths": volatile,
        "hard_boundary_volatile_ignored_paths": sorted(boundary_volatile),
        "preexisting_dirty_files": sorted(kinds),
        "deleted_files": sorted(p for p, k in kinds.items() if k == "deleted"),
        "renamed_files": renames,
        "file_states": states,
        "audit_coverage": {
            "git_status": True,
            "staged": True,
            "unstaged": True,
            "untracked": True,
            "ignored_nonvolatile": True,
            "volatile_ignored_excluded": True,
            "rename": True,
            "delete": True,
            "head": True,
            "branch": True,
        },
        "case_sensitive": observed_case_sensitive,
        "captured_at": _now(),
    }


def _resolved_session_root(value: Path | None = None) -> Path:
    return (
        value or (Path(tempfile.gettempdir()) / "wuyong-scope-sessions")
    ).expanduser().resolve()


def session_root(value: Path | None = None) -> Path:
    root = _resolved_session_root(value)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root


def repository_index_root() -> Path:
    """Return the bounded active-write index root."""
    root = session_root() / "repository-write-index"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return root


def _active_write_index_path(repository_id: str, root: Path | None) -> Path:
    directory = session_root(root) / "repository-write-index"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    return directory / f"{repository_id}.json"


def _with_index_integrity(payload: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(payload)
    result.pop("index_integrity_sha256", None)
    result["index_integrity_sha256"] = sha256_value(result)
    return result


def _write_active_write_index(path: Path, payload: Mapping[str, Any]) -> None:
    _atomic_write_session(path, _with_index_integrity(payload))


def _read_active_write_index(path: Path, repository_id: str) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as exc:
        raise GitScopeError(f"active write index unavailable: {exc}") from exc
    if not isinstance(payload, dict):
        raise GitScopeError("active write index is invalid")
    integrity = payload.get("index_integrity_sha256")
    if _with_index_integrity(payload).get("index_integrity_sha256") != integrity:
        raise GitScopeError("active write index integrity mismatch")
    if payload.get("repository_identity_sha256") != repository_id:
        raise GitScopeError("active write index repository mismatch")
    if not isinstance(payload.get("leases"), list):
        raise GitScopeError("active write index leases are invalid")
    return payload


def _session_repository_identity_hint(payload: Mapping[str, Any]) -> str:
    recorded = str(payload.get("repository_identity_sha256") or "")
    if recorded:
        return recorded
    repository = str(payload.get("repository_root") or "").strip()
    if not repository:
        baseline = payload.get("scope_baseline")
        if isinstance(baseline, Mapping):
            repository = str(baseline.get("repository_root") or "").strip()
    if not repository:
        return ""
    try:
        normalized = str(Path(repository).expanduser().resolve(strict=False))
    except OSError:
        return ""
    return sha256_value(normalized.casefold() if os.name == "nt" else normalized)


def _rebuild_active_write_index(
    repository_id: str, root: Path | None, *, now: datetime
) -> dict[str, Any]:
    """One-time compatibility scan; modern registrations use the index only."""

    leases: list[dict[str, Any]] = []
    diagnostics: list[str] = []
    for candidate in sorted(session_root(root).glob("*.json")):
        try:
            raw = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            diagnostics.append(candidate.name)
            continue
        if not isinstance(raw, Mapping) or _session_repository_identity_hint(raw) != repository_id:
            continue
        try:
            peer = load_scope_session(candidate.stem, root, require_active=False)
        except (GitScopeError, OSError):
            # Invalid same-repository evidence cannot be silently ignored.
            raise GitScopeError(f"active peer session is invalid: {candidate.name}")
        for lease in _live_active_write_leases(peer, now=now):
            leases.append({**lease, "scope_session_id": candidate.stem})
    return {
        "schema_version": 1,
        "repository_identity_sha256": repository_id,
        "leases": leases,
        "rebuild_diagnostics": diagnostics,
        "updated_at": _now(),
    }


def _load_or_rebuild_active_write_index(
    path: Path,
    repository_id: str,
    root: Path | None,
    *,
    now: datetime,
) -> dict[str, Any]:
    try:
        current = _read_active_write_index(path, repository_id)
    except GitScopeError:
        current = None
    if current is None:
        current = _rebuild_active_write_index(repository_id, root, now=now)
        _write_active_write_index(path, current)
    return current


def _live_index_leases(payload: Mapping[str, Any], *, now: datetime) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for raw in payload.get("leases") or []:
        if not isinstance(raw, Mapping):
            raise GitScopeError("active write index lease entry is invalid")
        expires = _parse_utc(raw.get("expires_at"))
        if expires is None:
            raise GitScopeError("active write index lease expiry is invalid")
        if expires <= now:
            continue
        session_id = str(raw.get("scope_session_id") or "")
        owner = str(raw.get("owner_identity") or "")
        paths = raw.get("write_paths")
        if (
            len(session_id) != 32
            or any(character not in HEX for character in session_id)
            or not owner
            or not isinstance(paths, list)
        ):
            raise GitScopeError("active write index live lease is invalid")
        try:
            normalized = sorted(set(normalize_repo_path(item) for item in paths))
        except GitScopeError as exc:
            raise GitScopeError("active write index lease paths are invalid") from exc
        result.append({**dict(raw), "write_paths": normalized})
    return result


def _validated_index_leases(
    payload: Mapping[str, Any],
    root: Path | None,
    repository_id: str,
    *,
    now: datetime,
) -> list[dict[str, Any]]:
    """Securely validate only the active shortlist named by the index."""

    result: list[dict[str, Any]] = []
    indexed = _live_index_leases(payload, now=now)
    session_ids = sorted({str(item.get("scope_session_id") or "") for item in indexed})
    for session_id in session_ids:
        try:
            peer = load_scope_session(session_id, root, require_active=False)
        except (GitScopeError, OSError) as exc:
            raise GitScopeError(f"indexed active peer session is invalid: {session_id}") from exc
        if peer.get("status") != "active":
            continue
        if peer.get("repository_identity_sha256") != repository_id:
            raise GitScopeError("indexed active peer repository mismatch")
        raw_by_owner = {
            str(item.get("owner_identity") or ""): item
            for item in peer.get("active_write_leases") or []
            if isinstance(item, Mapping)
        }
        live_by_owner = {
            lease["owner_identity"]: lease
            for lease in _live_active_write_leases(peer, now=now)
        }
        for indexed_lease in (
            item for item in indexed if item.get("scope_session_id") == session_id
        ):
            owner = str(indexed_lease.get("owner_identity") or "")
            raw = raw_by_owner.get(owner)
            projection_matches = raw is not None and all(
                raw.get(field) == indexed_lease.get(field)
                for field in (
                    "owner_identity",
                    "write_paths",
                    "acquired_at",
                    "updated_at",
                    "expires_at",
                )
            )
            if projection_matches:
                live = live_by_owner.get(owner)
                if live is not None:
                    result.append({**live, "scope_session_id": session_id})
                    continue
                recorded_expiry = _parse_utc(raw.get("expires_at"))
                if recorded_expiry is not None and recorded_expiry <= now:
                    continue
            # The index is persisted before the Session projection.  Missing
            # or malformed matching Session evidence can therefore be a crash
            # between those writes and remains conservatively live until the
            # already-bounded index expiry.
            result.append(indexed_lease)
    return result


def _session_path(session_id: str, root: Path | None = None) -> Path:
    if not isinstance(session_id, str) or len(session_id) != 32 or any(c not in HEX for c in session_id):
        raise GitScopeError("invalid scope_session_id")
    return session_root(root) / f"{session_id}.json"


def _with_integrity(session: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(session)
    result.pop("session_integrity_sha256", None)
    result["session_integrity_sha256"] = sha256_value(result)
    return result


def _legacy_text_list(value: Any, field: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise GitScopeError(f"legacy scope contract {field} must be an array")
    result: list[str] = []
    for item in value:
        text = str(item or "").strip()
        if not text:
            raise GitScopeError(f"legacy scope contract {field} contains an empty item")
        result.append(text)
    return result


def _canonicalize_legacy_contract(contract: Mapping[str, Any]) -> dict[str, Any]:
    goal = str(contract.get("primary_goal") or "").strip()
    if not goal:
        raise GitScopeError("legacy scope contract primary_goal is required")
    acceptance: list[dict[str, str]] = []
    seen: set[str] = set()
    raw_acceptance = contract.get("acceptance") or []
    if not isinstance(raw_acceptance, list):
        raise GitScopeError("legacy scope contract acceptance must be an array")
    for index, item in enumerate(raw_acceptance):
        if isinstance(item, str):
            identifier = f"A{index + 1}"
            criterion = item.strip()
        elif isinstance(item, Mapping):
            identifier = str(item.get("id") or f"A{index + 1}").strip()
            criterion = str(
                item.get("criterion") or item.get("text") or identifier
            ).strip()
        else:
            raise GitScopeError("legacy scope contract acceptance item is invalid")
        if not identifier or not criterion or identifier in seen:
            raise GitScopeError("legacy scope contract acceptance is invalid")
        seen.add(identifier)
        acceptance.append({"id": identifier, "criterion": criterion})

    def paths(field: str, *, allow_directory: bool = False) -> list[str]:
        return sorted(
            set(
                normalize_repo_path(item, allow_directory=allow_directory)
                for item in _legacy_text_list(contract.get(field), field)
            )
        )

    roots: list[dict[str, Any]] = []
    raw_roots = contract.get("expected_write_roots") or []
    if not isinstance(raw_roots, list):
        raise GitScopeError("legacy scope contract expected_write_roots must be an array")
    seen_roots: set[str] = set()
    for item in raw_roots:
        if isinstance(item, str):
            path, recursive = normalize_repo_path(item, allow_directory=True).rstrip("/"), True
        elif isinstance(item, Mapping):
            path = normalize_repo_path(
                str(item.get("path") or ""), allow_directory=True
            ).rstrip("/")
            recursive = item.get("recursive") is True
        else:
            raise GitScopeError("legacy scope contract expected_write_roots item is invalid")
        if not recursive or path in seen_roots:
            raise GitScopeError("legacy scope contract expected_write_roots is invalid")
        seen_roots.add(path)
        roots.append({"path": path, "recursive": True})
    normalized: dict[str, Any] = {
        "scope_semantics_version": 3,
        "primary_goal": goal,
        "acceptance": acceptance,
        "expected_write_paths": paths("expected_write_paths"),
        "expected_write_roots": sorted(roots, key=lambda item: item["path"]),
        "no_touch": paths("no_touch", allow_directory=True),
        "excluded_write_paths": paths(
            "excluded_write_paths", allow_directory=True
        ),
    }
    primary_output = str(contract.get("primary_output") or "").strip()
    if primary_output:
        normalized["primary_output"] = primary_output
    for field in ("in_scope", "out_of_scope", "constraints", "assumptions"):
        if field in contract and contract.get(field) is not None:
            normalized[field] = _legacy_text_list(contract.get(field), field)
    return normalized


def _validated_path_array(baseline: Mapping[str, Any], field: str) -> list[str]:
    value = baseline.get(field)
    if not isinstance(value, list):
        raise GitScopeError(f"scope baseline {field} must be an array")
    return [normalize_repo_path(item) for item in value]


def _validate_scope_baseline_shape(baseline: Mapping[str, Any]) -> None:
    if baseline.get("scope_baseline_status") != "available" or baseline.get("status") != "in_scope":
        raise GitScopeError("scope baseline is unavailable")
    if not isinstance(baseline.get("case_sensitive"), bool):
        raise GitScopeError("scope baseline case sensitivity is invalid")
    if not str(baseline.get("captured_at") or ""):
        raise GitScopeError("scope baseline timestamp is missing")
    states = baseline.get("file_states")
    if not isinstance(states, Mapping):
        raise GitScopeError("scope baseline file_states must be an object")
    workspace_mode = str(baseline.get("workspace_mode") or "git")
    if workspace_mode not in WORKSPACE_MODES:
        raise GitScopeError("scope baseline workspace mode is invalid")
    dirty = _validated_path_array(baseline, "preexisting_dirty_files")
    for field in (
        "staged_files",
        "unstaged_files",
        "untracked_files",
        "ignored_files",
        "deleted_files",
        "excluded_volatile_ignored_paths",
    ):
        _validated_path_array(baseline, field)
    if workspace_mode == "git" and set(states) != set(dirty):
        raise GitScopeError("scope baseline file_states do not match dirty files")
    if workspace_mode == "filesystem":
        workspace_files = _validated_path_array(baseline, "workspace_files")
        if set(states) != set(workspace_files) or dirty:
            raise GitScopeError("filesystem baseline file set is invalid")
    for path, state in states.items():
        if normalize_repo_path(path) != path or not isinstance(state, Mapping):
            raise GitScopeError("scope baseline file state is invalid")
        if not str(state.get("kind") or "") or not str(state.get("fingerprint") or ""):
            raise GitScopeError("scope baseline file fingerprint is missing")
    renames = baseline.get("renamed_files")
    if not isinstance(renames, list):
        raise GitScopeError("scope baseline renamed_files must be an array")
    for item in renames:
        if not isinstance(item, Mapping):
            raise GitScopeError("scope baseline rename is invalid")
        normalize_repo_path(item.get("from"))
        normalize_repo_path(item.get("to"))


def _normalize_legacy_file_states(baseline: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    states = baseline.get("file_states")
    if not isinstance(states, Mapping):
        raise GitScopeError("legacy scope baseline file_states must be an object")
    result: dict[str, dict[str, Any]] = {}
    for path, raw in states.items():
        if not isinstance(raw, Mapping) or "patch_atoms" not in raw:
            raise GitScopeError("legacy scope baseline file state shape is invalid")
        kind = str(raw.get("kind") or "")
        fingerprint = str(raw.get("fingerprint") or "")
        if kind == "tracked":
            result[path] = {
                "kind": "tracked",
                "state": "legacy_tracked_patch",
                "fingerprint": fingerprint,
                "legacy_patch_fingerprint": fingerprint,
            }
            continue
        if kind not in {"untracked", "ignored"}:
            raise GitScopeError("legacy scope baseline file kind is invalid")
        entry_kind = str(raw.get("entry_kind") or "")
        content = str(raw.get("content_sha256") or "")
        if entry_kind == "file" and content:
            normalized_fingerprint = content
        elif entry_kind == "symlink" and content:
            normalized_fingerprint = "symlink:" + content
        elif entry_kind == "missing":
            normalized_fingerprint = "missing"
        else:
            raise GitScopeError("legacy scope baseline entry fingerprint is invalid")
        result[path] = {
            "kind": kind,
            "state": entry_kind,
            "fingerprint": normalized_fingerprint,
        }
    return result


def _legacy_baseline_branch(payload: Mapping[str, Any]) -> str:
    """Return only a branch that the legacy baseline actually recorded."""

    baseline = payload.get("scope_baseline")
    if not isinstance(baseline, Mapping):
        return ""
    return str(baseline.get("branch") or "").strip()


def workspace_identity_sha256(
    workspace: Path, *, workspace_mode: str, case_sensitive: bool
) -> str:
    if workspace_mode == "filesystem":
        del case_sensitive
        stat_result = workspace.resolve(strict=True).stat()
        if stat_result.st_ino <= 0:
            raise GitScopeError(
                "filesystem workspace identity is unavailable on this volume"
            )
        return sha256_value(
            {
                "workspace_mode": "filesystem",
                "st_dev": stat_result.st_dev,
                "st_ino": stat_result.st_ino,
            }
        )
    text = str(workspace)
    if os.name == "nt":
        text = text.casefold()
    return sha256_value(text)


def workspace_path_is_within(
    candidate: Path, workspace: Path, *, case_sensitive: bool
) -> bool:
    lexical_candidate = Path(os.path.abspath(os.path.expanduser(str(candidate))))
    lexical_workspace = Path(os.path.abspath(os.path.expanduser(str(workspace))))
    resolved_workspace = workspace.resolve(strict=True)
    candidate_parts = tuple(
        unicodedata.normalize("NFC", part)
        for part in lexical_candidate.parts
    )
    workspace_parts = tuple(
        unicodedata.normalize("NFC", part)
        for part in lexical_workspace.parts
    )
    if not case_sensitive:
        candidate_parts = tuple(part.casefold() for part in candidate_parts)
        workspace_parts = tuple(part.casefold() for part in workspace_parts)
    if (
        len(candidate_parts) >= len(workspace_parts)
        and candidate_parts[: len(workspace_parts)] == workspace_parts
    ):
        return True
    if case_sensitive:
        candidate_folded = tuple(part.casefold() for part in candidate_parts)
        workspace_folded = tuple(part.casefold() for part in workspace_parts)
        if (
            len(candidate_folded) >= len(workspace_folded)
            and candidate_folded[: len(workspace_folded)] == workspace_folded
        ):
            return False
    resolved_candidate = lexical_candidate.resolve(strict=False)
    try:
        resolved_candidate.relative_to(resolved_workspace)
        return True
    except ValueError:
        pass
    for ancestor in (lexical_candidate, *lexical_candidate.parents):
        if not ancestor.exists() and not ancestor.is_symlink():
            continue
        try:
            if os.path.samefile(ancestor, resolved_workspace):
                return True
        except OSError as exc:
            raise GitScopeError(
                "Scope Session root containment cannot be verified"
            ) from exc
    return False


def _validated_repository_identity(
    repository_value: str,
    recorded_identity: Any = "",
    *,
    verify_git: bool = True,
    workspace_mode: str = "git",
    case_sensitive: bool = True,
) -> tuple[Path, str]:
    try:
        repository = (
            workspace_root(
                Path(repository_value), required_mode=workspace_mode
            )[0]
            if verify_git
            else Path(repository_value).resolve(strict=True)
        )
    except OSError as exc:
        raise GitScopeError("scope session repository is unavailable") from exc
    identity = workspace_identity_sha256(
        repository,
        workspace_mode=workspace_mode,
        case_sensitive=case_sensitive,
    )
    recorded = str(recorded_identity or "")
    if recorded and recorded != identity:
        raise GitScopeError("scope session repository identity mismatch")
    return repository, identity


def _validate_session_invariants(
    payload: Mapping[str, Any], session_id: str
) -> dict[str, Any]:
    if payload.get("schema_version") != SESSION_SCHEMA_VERSION:
        raise GitScopeError("unsupported scope session schema version")
    if payload.get("scope_session_id") != session_id:
        raise GitScopeError("scope session identity mismatch")
    if payload.get("status") not in {"active", "closed"}:
        raise GitScopeError("scope session status is invalid")
    baseline = payload.get("scope_baseline")
    contract = payload.get("scope_contract")
    if not isinstance(baseline, Mapping) or not isinstance(contract, Mapping):
        raise GitScopeError("scope session is incomplete")
    _validate_scope_baseline_shape(baseline)
    semantics_version = contract.get("scope_semantics_version")
    if semantics_version not in {3, 4}:
        raise GitScopeError("scope contract semantics version is invalid")
    if semantics_version == 4:
        kernel = contract.get("task_scope_kernel")
        required_kernel = {
            "primary_goal",
            "primary_output",
            "user_acceptance",
            "non_goals",
            "user_constraints",
            "explicit_no_touch",
            "kernel_sha256",
        }
        if not isinstance(kernel, Mapping) or set(kernel) != required_kernel:
            raise GitScopeError("task scope kernel is invalid")
        kernel_payload = {key: kernel[key] for key in required_kernel - {"kernel_sha256"}}
        if kernel.get("kernel_sha256") != "sha256:" + sha256_value(kernel_payload):
            raise GitScopeError("task scope kernel hash mismatch")
        derived = contract.get("derived_acceptance")
        if not isinstance(derived, list):
            raise GitScopeError("derived acceptance is invalid")
        derived_ids: set[str] = set()
        user_ids = {
            item.get("id") for item in kernel.get("user_acceptance", [])
            if isinstance(item, Mapping)
        }
        for item in derived:
            if not isinstance(item, Mapping) or set(item) != {"id", "criterion", "derived_from"}:
                raise GitScopeError("derived acceptance is invalid")
            identifier = str(item.get("id") or "").strip()
            criterion = str(item.get("criterion") or "").strip()
            source = str(item.get("derived_from") or "").strip()
            if not identifier or not criterion or not source or identifier in derived_ids or identifier in user_ids:
                raise GitScopeError("derived acceptance is invalid")
            if not (source.startswith("user_acceptance:") or source.startswith("evidence:sha256:")):
                raise GitScopeError("derived acceptance source is invalid")
            derived_ids.add(identifier)
        findings = contract.get("follow_up_findings")
        if not isinstance(findings, list):
            raise GitScopeError("follow-up findings are invalid")
        finding_ids: set[str] = set()
        for item in findings:
            if not isinstance(item, Mapping) or not {"id", "summary"} <= set(item) or set(item) - {
                "id", "summary", "evidence_ref"
            }:
                raise GitScopeError("follow-up findings are invalid")
            identifier = str(item.get("id") or "").strip()
            if not identifier or not str(item.get("summary") or "").strip() or identifier in finding_ids:
                raise GitScopeError("follow-up findings are invalid")
            finding_ids.add(identifier)
    repository_value = str(payload.get("repository_root") or "").strip()
    if not repository_value:
        raise GitScopeError("scope session repository is missing")
    workspace_mode = str(
        payload.get("workspace_mode") or baseline.get("workspace_mode") or "git"
    )
    if workspace_mode not in WORKSPACE_MODES:
        raise GitScopeError("scope session workspace mode is invalid")
    case_sensitive = baseline.get("case_sensitive") is not False
    repository, identity = _validated_repository_identity(
        repository_value,
        payload.get("repository_identity_sha256"),
        verify_git=False,
        workspace_mode=workspace_mode,
        case_sensitive=case_sensitive,
    )
    baseline_repository = str(baseline.get("repository_root") or "").strip()
    if not baseline_repository:
        raise GitScopeError("scope baseline repository is missing")
    try:
        baseline_path = Path(baseline_repository).resolve(strict=True)
    except OSError as exc:
        raise GitScopeError("scope baseline repository is unavailable") from exc
    baseline_identity = workspace_identity_sha256(
        baseline_path,
        workspace_mode=workspace_mode,
        case_sensitive=case_sensitive,
    )
    if baseline_identity != identity:
        raise GitScopeError("scope baseline repository mismatch")
    if str(baseline.get("workspace_mode") or "git") != workspace_mode:
        raise GitScopeError("scope session workspace mode mismatch")
    baseline_head = str(payload.get("baseline_head_sha") or "")
    if workspace_mode == "git":
        if (
            len(baseline_head) != 40
            or any(character not in HEX for character in baseline_head)
            or baseline.get("head_sha") != baseline_head
        ):
            raise GitScopeError("scope baseline HEAD mismatch")
    elif baseline_head or baseline.get("head_sha") or baseline.get("branch"):
        raise GitScopeError("filesystem baseline must not contain Git identity")
    if payload.get("scope_contract_sha256") != sha256_value(contract):
        raise GitScopeError("scope contract hash mismatch")
    baseline_branch = str(payload.get("baseline_branch") or "")
    nested_branch = str(baseline.get("branch") or "")
    if baseline_branch != nested_branch:
        raise GitScopeError("scope baseline branch mismatch")
    expected_dirty_hash = sha256_value(baseline.get("file_states") or {})
    if payload.get("baseline_dirty_snapshot_hash") != expected_dirty_hash:
        raise GitScopeError("scope baseline state hash mismatch")
    if not isinstance(payload.get("runtime_bindings"), Mapping):
        raise GitScopeError("scope runtime bindings are invalid")
    if not isinstance(payload.get("active_write_paths"), list) or not isinstance(
        payload.get("active_write_leases"), list
    ):
        raise GitScopeError("scope active write state is invalid")
    completion_record = payload.get("verified_completion_record") or {}
    if not isinstance(completion_record, Mapping):
        raise GitScopeError("verified completion record is invalid")
    if completion_record:
        if payload.get("status") != "closed":
            raise GitScopeError("active Scope session cannot have verified completion")
        if semantics_version != 4:
            raise GitScopeError("legacy Scope session cannot have verified completion")
        _validate_verified_completion_record(completion_record)
        if completion_record.get("scope_session_id") != session_id:
            raise GitScopeError("verified completion Scope session mismatch")
        if completion_record.get("scope_contract_sha256") != payload.get(
            "scope_contract_sha256"
        ):
            raise GitScopeError("verified completion Scope contract mismatch")
        if completion_record.get("repository_identity_sha256") != identity:
            raise GitScopeError("verified completion repository mismatch")
        if completion_record.get("task_kernel_sha256") != kernel.get("kernel_sha256"):
            raise GitScopeError("verified completion task kernel mismatch")
        if completion_record.get("closed_at") != payload.get("closed_at"):
            raise GitScopeError("verified completion close timestamp mismatch")
    result = dict(payload)
    result["repository_root"] = str(repository)
    result["repository_identity_sha256"] = identity
    result["workspace_mode"] = workspace_mode
    result["verified_completion_record"] = dict(completion_record)
    return result


def _migrate_legacy_scope_session(
    payload: Mapping[str, Any], session_id: str
) -> dict[str, Any]:
    """Normalize an integrity-valid pre-v5 session without restoring old gates."""

    if payload.get("session_id") != session_id or payload.get("scope_session_id"):
        raise GitScopeError("scope session identity mismatch")
    baseline = payload.get("scope_baseline")
    contract = payload.get("scope_contract")
    if not isinstance(baseline, Mapping) or not isinstance(contract, Mapping):
        raise GitScopeError("legacy scope session is incomplete")
    _validate_scope_baseline_shape(baseline)
    repository_value = str(
        payload.get("repository_root") or baseline.get("repository_root") or ""
    ).strip()
    if not repository_value:
        raise GitScopeError("legacy scope session repository is missing")
    repository, repository_identity = _validated_repository_identity(
        repository_value, payload.get("repository_identity_sha256")
    )
    baseline_repository = str(baseline.get("repository_root") or "").strip()
    try:
        baseline_path = Path(baseline_repository).resolve(strict=True)
    except OSError as exc:
        raise GitScopeError("legacy scope baseline repository is unavailable") from exc
    repository_key = str(repository).casefold() if os.name == "nt" else str(repository)
    baseline_key = (
        str(baseline_path).casefold() if os.name == "nt" else str(baseline_path)
    )
    if baseline_key != repository_key:
        raise GitScopeError("legacy scope baseline repository mismatch")
    legacy_dirty_hash = sha256_value(
        {
            "dirty": baseline.get("preexisting_dirty_files") or [],
            "states": baseline.get("file_states") or {},
        }
    )
    if payload.get("baseline_dirty_snapshot_hash") != legacy_dirty_hash:
        raise GitScopeError("legacy scope baseline state hash mismatch")
    expected_patch_hashes = {
        path: state.get("fingerprint")
        for path, state in (baseline.get("file_states") or {}).items()
    }
    if payload.get("baseline_patch_hashes") != expected_patch_hashes:
        raise GitScopeError("legacy scope baseline patch hashes mismatch")
    baseline_copy = dict(baseline)
    normalized_states = _normalize_legacy_file_states(baseline)
    volatile_legacy_ignored = {
        path
        for path, state in normalized_states.items()
        if state.get("kind") == "ignored" and _is_volatile_ignored_path(path)
    }
    for path in volatile_legacy_ignored:
        normalized_states.pop(path, None)
    baseline_copy["file_states"] = normalized_states
    baseline_copy["preexisting_dirty_files"] = [
        path
        for path in baseline.get("preexisting_dirty_files") or []
        if path not in volatile_legacy_ignored
    ]
    baseline_copy["ignored_files"] = [
        path
        for path in baseline.get("ignored_files") or []
        if path not in volatile_legacy_ignored
    ]
    baseline_copy["excluded_volatile_ignored_paths"] = sorted(
        set(baseline.get("excluded_volatile_ignored_paths") or [])
        | volatile_legacy_ignored
    )
    baseline_branch = _legacy_baseline_branch(payload)
    if baseline_branch:
        baseline_copy["branch"] = baseline_branch
    created_at = str(
        payload.get("created_at") or baseline_copy.get("captured_at") or ""
    )
    baseline_head = str(
        payload.get("baseline_head_sha") or baseline_copy.get("head_sha") or ""
    )
    if (
        len(baseline_head) != 40
        or any(character not in HEX for character in baseline_head)
        or baseline_copy.get("head_sha") != baseline_head
    ):
        raise GitScopeError("legacy scope baseline HEAD mismatch")
    _profile_git_process(["cat-file", "-e"])
    probe = subprocess.run(
        ["git", "-C", str(repository), "cat-file", "-e", f"{baseline_head}^{{commit}}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        shell=False,
        check=False,
    )
    if probe.returncode != 0:
        raise GitScopeError("legacy scope baseline commit is unavailable")
    if payload.get("scope_contract_sha256") != sha256_value(contract):
        raise GitScopeError("legacy scope contract hash mismatch")
    canonical_contract = _canonicalize_legacy_contract(contract)
    migrated = {
        "schema_version": SESSION_SCHEMA_VERSION,
        "scope_session_id": session_id,
        "repository_root": str(repository),
        "repository_identity_sha256": repository_identity,
        "workspace_mode": "git",
        "status": str(payload.get("status") or ""),
        "scope_contract": canonical_contract,
        "scope_contract_sha256": sha256_value(canonical_contract),
        "scope_baseline": baseline_copy,
        "baseline_head_sha": baseline_head,
        "baseline_branch": baseline_branch,
        "baseline_dirty_snapshot_hash": sha256_value(
            baseline_copy.get("file_states") or {}
        ),
        "runtime_bindings": {},
        "active_write_paths": [],
        "active_write_leases": [],
        "verified_completion_record": {},
        "created_at": created_at,
        "updated_at": created_at,
    }
    return _validate_session_invariants(_with_integrity(migrated), session_id)


@contextmanager
def _session_lock(path: Path) -> Iterator[None]:
    lock = path.with_suffix(path.suffix + ".lock")
    deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
    descriptor: int | None = None
    while descriptor is None:
        try:
            descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.write(descriptor, stable_json_bytes({"pid": os.getpid(), "created_at": _now()}))
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise GitScopeError("scope session lock timeout")
            time.sleep(0.025)
    try:
        yield
    finally:
        if descriptor is not None:
            os.close(descriptor)
        try:
            lock.unlink()
        except FileNotFoundError:
            pass


def _atomic_write_session(path: Path, session: Mapping[str, Any]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Keep the target extension for extension-sensitive Windows file filters.
    # Atomic replacement and persistence failure handling remain mandatory.
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp{path.suffix}")
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    descriptor = os.open(temporary, flags, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(stable_json_bytes(session) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def load_scope_session(
    session_id: str,
    root: Path | None = None,
    *,
    require_active: bool = True,
) -> dict[str, Any]:
    path = _session_path(session_id, root)
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ScopeSessionUnavailableError(f"scope session unavailable: {exc}") from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise GitScopeError(f"scope session JSON is invalid: {exc}") from exc
    if not isinstance(payload, dict):
        raise GitScopeError("scope session identity mismatch")
    integrity = payload.get("session_integrity_sha256")
    if _with_integrity(payload).get("session_integrity_sha256") != integrity:
        raise GitScopeError("scope session integrity mismatch")
    if payload.get("schema_version") == SESSION_SCHEMA_VERSION and payload.get("scope_session_id") == session_id:
        with _profile_phase("current_session_load"):
            normalized = _validate_session_invariants(payload, session_id)
    elif payload.get("scope_session_id") == session_id and "schema_version" in payload:
        raise GitScopeError("unsupported scope session schema version")
    elif payload.get("session_id") == session_id and "schema_version" not in payload:
        with _profile_phase("legacy_session_upgrade"):
            normalized = _migrate_legacy_scope_session(payload, session_id)
            # Persist the integrity-validated current representation once so
            # every later load takes the zero-Git current-session fast path.
            _atomic_write_session(path, normalized)
    else:
        raise GitScopeError("scope session identity mismatch")
    if require_active and normalized.get("status") != "active":
        raise GitScopeError("scope session is closed or invalid")
    return normalized


def save_scope_session(session: Mapping[str, Any], root: Path | None = None) -> None:
    session_id = str(session.get("scope_session_id") or "")
    path = _session_path(session_id, root)
    candidate = _with_integrity(session)
    _validate_session_invariants(candidate, session_id)
    _atomic_write_session(path, candidate)


def create_scope_session(
    repository: Path,
    contract: Mapping[str, Any],
    root: Path | None = None,
    *,
    session_id: str | None = None,
    runtime_bindings: Mapping[str, Any] | None = None,
    repository_verified: bool = False,
    case_sensitive: bool | None = None,
    workspace_mode: str = "",
) -> dict[str, Any]:
    if repository_verified:
        repository_path = filesystem_root(repository)
        resolved_mode = str(workspace_mode or "git")
        if resolved_mode not in WORKSPACE_MODES:
            raise GitScopeError("workspace mode is invalid")
    else:
        repository_path, resolved_mode = workspace_root(
            repository, required_mode=workspace_mode
        )
    resolved_case_sensitive = (
        workspace_case_sensitive(repository_path, resolved_mode)
        if case_sensitive is None
        else case_sensitive
    )
    identifier = session_id or uuid.uuid4().hex
    unresolved_session_root = _resolved_session_root(root)
    if workspace_path_is_within(
        unresolved_session_root,
        repository_path,
        case_sensitive=resolved_case_sensitive,
    ):
        raise GitScopeError("Scope Session root must be outside the repository")
    baseline = capture_git_snapshot(
        repository_path,
        scope_contract=contract,
        root_is_verified=True,
        case_sensitive=resolved_case_sensitive,
        workspace_mode=resolved_mode,
    )
    if baseline.get("scope_baseline_status") != "available":
        return baseline
    path = _session_path(identifier, root)
    repository_path = Path(str(baseline["repository_root"])).resolve(strict=True)
    session = {
        "schema_version": SESSION_SCHEMA_VERSION,
        "scope_session_id": identifier,
        "repository_root": str(repository_path),
        "repository_identity_sha256": workspace_identity_sha256(
            repository_path,
            workspace_mode=resolved_mode,
            case_sensitive=baseline.get("case_sensitive") is not False,
        ),
        "workspace_mode": resolved_mode,
        "status": "active",
        "scope_contract": dict(contract),
        "scope_contract_sha256": sha256_value(contract),
        "scope_baseline": baseline,
        "baseline_head_sha": baseline["head_sha"],
        "baseline_branch": baseline.get("branch", ""),
        "baseline_dirty_snapshot_hash": sha256_value(baseline.get("file_states", {})),
        "runtime_bindings": dict(runtime_bindings or {}),
        "active_write_paths": [],
        "active_write_leases": [],
        "verified_completion_record": {},
        "created_at": _now(),
        "updated_at": _now(),
    }
    with _session_lock(path):
        if path.exists():
            raise GitScopeError("scope session already exists")
        _atomic_write_session(path, _with_integrity(session))
    return load_scope_session(identifier, root)


def update_scope_session(
    session: dict[str, Any],
    root: Path | None = None,
    *,
    reconciled_baseline_branch: str = "",
    allow_closed_follow_up: bool = False,
) -> None:
    session_id = str(session.get("scope_session_id") or "")
    path = _session_path(session_id, root)
    expected = session.get("session_integrity_sha256")
    with _session_lock(path):
        current = load_scope_session(
            session_id, root, require_active=not allow_closed_follow_up
        )
        if allow_closed_follow_up and current.get("status") != "closed":
            raise GitScopeError("follow-up update requires a closed Scope Session")
        if expected != current.get("session_integrity_sha256"):
            raise GitScopeError("scope session concurrent update detected")
        updated = dict(session)
        proposed_branch = str(reconciled_baseline_branch or "").strip()
        workspace_mode = str(current.get("workspace_mode") or "git")
        if proposed_branch and workspace_mode != "git":
            raise GitScopeError(
                "filesystem workspace does not support baseline branch reconciliation"
            )
        current_branch = str(current.get("baseline_branch") or "")
        incoming_baseline = updated.get("scope_baseline")
        if not isinstance(incoming_baseline, Mapping):
            raise GitScopeError("scope baseline is missing")
        incoming_branch = str(updated.get("baseline_branch") or "")
        incoming_nested_branch = str(incoming_baseline.get("branch") or "")
        if incoming_branch != current_branch or incoming_nested_branch != current_branch:
            raise GitScopeError("baseline branch must use atomic reconciliation")
        if proposed_branch:
            live = capture_git_snapshot(
                Path(str(current["repository_root"])), workspace_mode="git"
            )
            if live.get("scope_baseline_status") != "available":
                raise GitScopeError("cannot reconcile baseline branch without Git evidence")
            if live.get("head_sha") != current.get("baseline_head_sha"):
                raise GitScopeError(
                    "baseline branch reconciliation requires unchanged baseline HEAD"
                )
            if live.get("branch") != proposed_branch:
                raise GitScopeError(
                    "reconciled baseline branch must equal the live Git branch"
                )
            if current_branch and current_branch != proposed_branch:
                raise GitScopeError("recorded baseline branch cannot be replaced")
            updated["baseline_branch"] = proposed_branch
            updated["scope_baseline"] = {
                **incoming_baseline,
                "branch": proposed_branch,
            }
        updated["updated_at"] = _now()
        candidate = _with_integrity(updated)
        _validate_session_invariants(candidate, session_id)
        _atomic_write_session(path, candidate)


def close_scope_session(
    session: dict[str, Any],
    root: Path | None = None,
) -> dict[str, Any]:
    """Compatibility API returning only the canonical closed Session.

    New administrative callers should use ``close_scope_session_result`` so a
    post-close derived-index warning remains machine-readable.  This adapter
    preserves the historical persisted-mapping return contract and emits any
    cleanup warning rather than turning an already persisted close into an
    exception.
    """

    result = close_scope_session_result(session, root)
    for warning in result["cleanup"]["warnings"]:
        warnings.warn(
            f"{warning['code']}: {warning['message']}",
            RuntimeWarning,
            stacklevel=2,
        )
    return result["scope_session"]


def close_scope_session_result(
    session: dict[str, Any],
    root: Path | None = None,
) -> dict[str, Any]:
    """Return an administrative close plus structured cleanup diagnostics.

    The canonical Session is closed before the derived active-write index is
    cleaned.  Return that already-validated persisted projection even when a
    corrupt peer makes the derived-index cleanup unavailable; the structured
    warning keeps the close observable without inventing a completion fact.
    """

    persisted, cleanup_warnings = _close_scope_session(
        session,
        root,
        verified_completion_material=None,
        tolerate_post_close_cleanup_failure=True,
    )
    return {
        "scope_session": persisted,
        "task_completion_claimed": False,
        "cleanup": {
            "status": "warning" if cleanup_warnings else "complete",
            "warnings": [
                {
                    "code": "active_write_index_cleanup_failed",
                    "message": warning,
                }
                for warning in cleanup_warnings
            ],
        },
    }


def _close_scope_session_with_verified_completion(
    session: dict[str, Any],
    root: Path | None,
    verified_completion_material: Mapping[str, Any],
) -> tuple[dict[str, Any], list[str]]:
    """Private completion path; callers cannot serialize its pre-close authority."""

    return _close_scope_session(
        session,
        root,
        verified_completion_material=verified_completion_material,
        tolerate_post_close_cleanup_failure=True,
    )


def _close_scope_session(
    session: dict[str, Any],
    root: Path | None,
    *,
    verified_completion_material: Mapping[str, Any] | None,
    tolerate_post_close_cleanup_failure: bool,
) -> tuple[dict[str, Any], list[str]]:
    session_id = str(session.get("scope_session_id") or "")
    path = _session_path(session_id, root)
    expected = session.get("session_integrity_sha256")
    repository_id = str(session.get("repository_identity_sha256") or "")
    coordination_root = session_root(root) / "repository-write-locks"
    coordination_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    coordination_path = coordination_root / f"{repository_id}.coord"
    with _session_lock(coordination_path):
        with _session_lock(path):
            current = load_scope_session(session_id, root)
            if expected != current.get("session_integrity_sha256"):
                raise GitScopeError("scope session concurrent close detected")
            if verified_completion_material is not None:
                close_diff = calculate_actual_diff(current)
                expected_diff = str(
                    verified_completion_material.get("final_task_diff_sha256") or ""
                )
                if not expected_diff or close_diff.get("task_diff_sha256") != expected_diff:
                    raise GitScopeError(
                        "verified completion final diff changed before atomic close"
                    )
            # The canonical Session is the close operation's linearization
            # point.  Persist it first: if index cleanup then fails, validators
            # safely discard the stale index entry after observing `closed`.
            # Reversing these writes could lose a live conflict on a crash.
            _set_active_write_leases(current, [])
            current["status"] = "closed"
            current["closed_at"] = _now()
            current["updated_at"] = current["closed_at"]
            current["verified_completion_record"] = (
                _verified_completion_record(
                    verified_completion_material,
                    closed_at=current["closed_at"],
                )
                if verified_completion_material is not None
                else {}
            )
            persisted = _with_integrity(current)
            _validate_session_invariants(persisted, session_id)
            _atomic_write_session(path, persisted)
            index_path = _active_write_index_path(repository_id, root)
            try:
                index = _load_or_rebuild_active_write_index(
                    index_path, repository_id, root, now=_utc_now()
                )
                index["leases"] = [
                    lease
                    for lease in _validated_index_leases(
                        index, root, repository_id, now=_utc_now()
                    )
                    if lease.get("scope_session_id") != session_id
                ]
                index["updated_at"] = _now()
                _write_active_write_index(index_path, index)
            except (OSError, GitScopeError) as exc:
                if not tolerate_post_close_cleanup_failure:
                    raise
                return persisted, [
                    "active write index cleanup failed after atomic close: " + str(exc)
                ]
            return persisted, []


def _write_path_key(path: str, *, case_sensitive: bool) -> str:
    normalized = unicodedata.normalize("NFC", path)
    return normalized if case_sensitive else normalized.casefold()


def register_active_write_paths(
    session_id: str,
    paths: list[str],
    root: Path | None = None,
    *,
    owner_identity: str | None = None,
    lease_seconds: int | None = None,
) -> dict[str, Any]:
    """Register concrete task writes for cross-session serialization.

    This is a concurrency ownership record, not a write ACL and not a user
    authorization step.  Expected-path hints never participate in the check.
    A repository-scoped coordination lock makes competing registrations atomic.
    """

    normalized = sorted(set(normalize_repo_path(item) for item in paths))
    if not normalized:
        raise GitScopeError("active write paths must not be empty")
    current = load_scope_session(session_id, root)
    repository_id = str(current.get("repository_identity_sha256") or "")
    if not repository_id:
        raise GitScopeError("scope session repository identity is missing")
    owner = _owner_identity(session_id, owner_identity)
    duration = _lease_seconds(lease_seconds)
    coordination_root = session_root(root) / "repository-write-locks"
    coordination_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    coordination_path = coordination_root / f"{repository_id}.coord"
    with _session_lock(coordination_path):
        now = _utc_now()
        current = load_scope_session(session_id, root)
        current_leases = _live_active_write_leases(current, now=now)
        index_path = _active_write_index_path(repository_id, root)
        index = _load_or_rebuild_active_write_index(
            index_path, repository_id, root, now=now
        )
        indexed_leases = _validated_index_leases(
            index, root, repository_id, now=now
        )
        case_sensitive = current.get("scope_baseline", {}).get("case_sensitive", True) is not False
        requested_by_key = {
            _write_path_key(item, case_sensitive=case_sensitive): item
            for item in normalized
        }
        conflicts: list[dict[str, Any]] = []
        for peer_lease in indexed_leases:
            peer_id = str(peer_lease.get("scope_session_id") or "")
            if peer_id == session_id and peer_lease.get("owner_identity") == owner:
                continue
            peer_by_key = {
                _write_path_key(item, case_sensitive=case_sensitive): item
                for item in peer_lease.get("write_paths") or []
            }
            overlap = sorted(
                requested_by_key[key]
                for key in requested_by_key.keys() & peer_by_key.keys()
            )
            if overlap:
                conflicts.append(
                    {
                        "scope_session_id": peer_id,
                        "owner_identity": peer_lease.get("owner_identity"),
                        "conflicting_paths": overlap,
                        "lease_expires_at": peer_lease.get("expires_at"),
                    }
                )
        if conflicts:
            return {
                "status": "path_conflict",
                "action": "serialize",
                "scope_session_id": session_id,
                "requested_write_paths": normalized,
                "conflicts": conflicts,
            }
        previous = next(
            (lease for lease in current_leases if lease["owner_identity"] == owner),
            None,
        )
        combined = sorted(set((previous or {}).get("write_paths") or []) | set(normalized))
        acquired_at = str((previous or {}).get("acquired_at") or now.isoformat().replace("+00:00", "Z"))
        lease = {
            "owner_identity": owner,
            "write_paths": combined,
            "acquired_at": acquired_at,
            "updated_at": now.isoformat().replace("+00:00", "Z"),
            "expires_at": (now + timedelta(seconds=duration)).isoformat().replace("+00:00", "Z"),
        }
        current_leases = [
            item for item in current_leases if item["owner_identity"] != owner
        ]
        current_leases.append(lease)
        indexed_leases = [
            item
            for item in indexed_leases
            if not (
                item.get("scope_session_id") == session_id
                and item.get("owner_identity") == owner
            )
        ]
        indexed_leases.append({**lease, "scope_session_id": session_id})
        index["leases"] = indexed_leases
        index["updated_at"] = _now()
        # Persist ownership before the diagnostic Session projection.  A crash
        # can therefore leave a conservative expiring lease, never a missed
        # conflict.
        _write_active_write_index(index_path, index)
        _set_active_write_leases(current, current_leases)
        update_scope_session(current, root)
        return {
            "status": "write_set_registered",
            "action": "continue",
            "scope_session_id": session_id,
            "active_write_paths": current["active_write_paths"],
            "active_write_lease": lease,
            "path_conflict": False,
        }


def unregister_active_write_paths(
    session_id: str,
    root: Path | None = None,
    *,
    owner_identity: str | None = None,
) -> dict[str, Any]:
    """Release one owner's active-write lease; this operation is idempotent."""

    current = load_scope_session(session_id, root)
    repository_id = str(current.get("repository_identity_sha256") or "")
    if not repository_id:
        raise GitScopeError("scope session repository identity is missing")
    owner = _owner_identity(session_id, owner_identity)
    coordination_root = session_root(root) / "repository-write-locks"
    coordination_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    coordination_path = coordination_root / f"{repository_id}.coord"
    with _session_lock(coordination_path):
        current = load_scope_session(session_id, root)
        index_path = _active_write_index_path(repository_id, root)
        index = _load_or_rebuild_active_write_index(
            index_path, repository_id, root, now=_utc_now()
        )
        index["leases"] = [
            lease
            for lease in _validated_index_leases(
                index, root, repository_id, now=_utc_now()
            )
            if not (
                lease.get("scope_session_id") == session_id
                and lease.get("owner_identity") == owner
            )
        ]
        index["updated_at"] = _now()
        _write_active_write_index(index_path, index)
        leases = [
            lease
            for lease in _live_active_write_leases(current)
            if lease["owner_identity"] != owner
        ]
        _set_active_write_leases(current, leases)
        update_scope_session(current, root)
    return {
        "status": "write_set_released",
        "scope_session_id": session_id,
        "owner_identity": owner,
        "active_write_paths": current["active_write_paths"],
    }


def _committed_delta(root: Path, baseline_head: str, current_head: str) -> tuple[list[str], list[dict[str, str]], str]:
    if baseline_head == current_head:
        return [], [], "not_needed"
    _profile_git_process(["cat-file", "-e"])
    exists = subprocess.run(
        ["git", "-C", str(root), "cat-file", "-e", f"{baseline_head}^{{commit}}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        shell=False,
        check=False,
    )
    if exists.returncode != 0:
        raise GitScopeError("baseline HEAD is unavailable for reconciliation")
    raw = _run_git(root, ["diff", "--name-status", "-z", baseline_head, current_head])
    tokens = raw.split(b"\0")
    files: list[str] = []
    renames: list[dict[str, str]] = []
    index = 0
    while index < len(tokens):
        if not tokens[index]:
            index += 1
            continue
        status = tokens[index].decode("ascii", "replace")
        index += 1
        if index >= len(tokens):
            raise GitScopeError("invalid committed diff record")
        first = normalize_repo_path(tokens[index].decode("utf-8", "surrogateescape"))
        index += 1
        if status.startswith(("R", "C")):
            if index >= len(tokens):
                raise GitScopeError("invalid committed rename record")
            second = normalize_repo_path(tokens[index].decode("utf-8", "surrogateescape"))
            index += 1
            files.extend((first, second))
            renames.append({"from": first, "to": second})
        else:
            files.append(first)
    _profile_git_process(["merge-base", "--is-ancestor"])
    ancestor = subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", baseline_head, current_head],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        shell=False,
        check=False,
    )
    mode = "fast_forward" if ancestor.returncode == 0 else "divergent_diff"
    return sorted(set(files)), renames, mode


def _tracked_paths_differing_from_baseline(
    root: Path, baseline_head: str
) -> set[str] | None:
    """Return one bulk content-level Git delta for tracked working-tree paths.

    On protected Windows worktrees Git can report a stat-only ``M`` entry even
    when the filtered blob is byte-identical to the baseline commit. Scope is
    defined by the actual Git content delta, not that status-cache noise.
    Unexpected Git failures return ``None`` so callers conservatively keep all
    status candidates.  A single bulk query avoids one Git subprocess per file.
    """

    if not baseline_head:
        return None
    _profile_git_process(["diff", "--name-only"])
    result = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "diff",
            "--name-only",
            "-z",
            "--no-ext-diff",
            baseline_head,
            "--",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        shell=False,
        check=False,
    )
    if result.returncode != 0:
        return None
    return set(_decode_nul(result.stdout))


def _legacy_pruned_volatile_segments(
    baseline: Mapping[str, Any], *, case_sensitive: bool
) -> set[str]:
    coverage = baseline.get("audit_coverage")
    if not isinstance(coverage, Mapping):
        return set()
    if coverage.get("ignored_volatile") != "excluded_by_policy":
        return set()
    raw = coverage.get("volatile_ignored_segments") or []
    if not isinstance(raw, list):
        return set()
    result: set[str] = set()
    for item in raw:
        if (
            not isinstance(item, str)
            or not item.strip()
            or "/" in item
            or "\\" in item
        ):
            continue
        normalized = unicodedata.normalize("NFC", item.strip())
        result.add(normalized if case_sensitive else normalized.casefold())
    return result


def _path_contains_segment(
    path: str, segments: set[str], *, case_sensitive: bool
) -> bool:
    parts = {
        part if case_sensitive else part.casefold()
        for part in PurePosixPath(path).parts
    }
    return bool(parts & segments)


def _filesystem_actual_diff(
    baseline: Mapping[str, Any], current: Mapping[str, Any]
) -> dict[str, Any]:
    baseline_states = dict(baseline.get("file_states") or {})
    current_states = dict(current.get("file_states") or {})
    changed: set[str] = set()
    task_states: dict[str, Any] = {}
    for path in sorted(set(baseline_states) | set(current_states)):
        before = baseline_states.get(path)
        now = current_states.get(path)
        if now is None:
            now = {
                "kind": "filesystem",
                "state": "missing",
                "size": 0,
                "fingerprint": "missing",
            }
        if before != now:
            changed.add(path)
            task_states[path] = now
    structural_directories = {
        path
        for path in changed
        if (
            baseline_states.get(path) is None
            and (current_states.get(path) or {}).get("state") == "directory"
        )
        or (
            (baseline_states.get(path) or {}).get("state") == "directory"
            and (current_states.get(path) is None)
        )
    }
    for path in structural_directories:
        if any(
            other != path and other.startswith(path + "/")
            for other in changed
        ):
            changed.remove(path)
            task_states.pop(path, None)
    payload = {
        "status": "in_scope",
        "scope_baseline_status": "available",
        "workspace_mode": "filesystem",
        "actual_changed_files": sorted(changed),
        "task_changed_file_states": {
            key: task_states[key] for key in sorted(task_states)
        },
        "current_file_states": current_states,
        "preexisting_dirty_files": [],
        "baseline_file_states": baseline_states,
        "preexisting_ignored_files": [],
        "excluded_volatile_ignored_paths": sorted(
            set(baseline.get("excluded_volatile_ignored_paths") or [])
            | set(current.get("excluded_volatile_ignored_paths") or [])
        ),
        "legacy_boundary_volatile_paths": [],
        "renamed_files": [],
        "baseline_head_sha": "",
        "current_head_sha": "",
        "baseline_branch": "",
        "current_branch": "",
        "head_reconciled": False,
        "head_reconciliation": "not_applicable",
    }
    payload["task_diff_sha256"] = sha256_value(
        {
            "workspace_mode": "filesystem",
            "files": payload["actual_changed_files"],
            "states": payload["task_changed_file_states"],
            "renames": [],
            "heads": ["", ""],
        }
    )
    return payload


def calculate_actual_diff(session: Mapping[str, Any]) -> dict[str, Any]:
    with _profile_phase("calculate_actual_diff"):
        baseline = session.get("scope_baseline")
        if not isinstance(baseline, Mapping):
            raise GitScopeError("scope baseline is missing")
        scope_contract = session.get("scope_contract")
        workspace_mode = str(
            session.get("workspace_mode")
            or baseline.get("workspace_mode")
            or "git"
        )
        current = capture_git_snapshot(
            Path(str(session.get("repository_root") or "")),
            scope_contract=scope_contract if isinstance(scope_contract, Mapping) else None,
            root_is_verified=True,
            workspace_mode=workspace_mode,
        )
    if current.get("scope_baseline_status") != "available":
        return current
    if workspace_mode == "filesystem":
        return _filesystem_actual_diff(baseline, current)
    root = Path(str(current["repository_root"])).resolve(strict=True)
    baseline_states = baseline.get("file_states") or {}
    current_kinds = {
        **{p: "unstaged" for p in current.get("unstaged_files", [])},
        **{p: "staged" for p in current.get("staged_files", [])},
        **{p: "untracked" for p in current.get("untracked_files", [])},
        **{p: "ignored" for p in current.get("ignored_files", [])},
        **{p: "deleted" for p in current.get("deleted_files", [])},
    }
    current_states = dict(current.get("file_states") or {})
    case_sensitive = current.get("case_sensitive", True) is not False
    hard_boundaries = _hard_boundary_patterns(
        scope_contract if isinstance(scope_contract, Mapping) else None
    )
    legacy_pruned_segments = _legacy_pruned_volatile_segments(
        baseline, case_sensitive=case_sensitive
    )
    legacy_boundary_volatile = {
        path
        for path in baseline.get("excluded_volatile_ignored_paths") or []
        if legacy_pruned_segments
        and (path if case_sensitive else path.casefold()) not in legacy_pruned_segments
        and _matches_hard_boundary(
            path, hard_boundaries, case_sensitive=case_sensitive
        )
    }
    legacy_boundary_volatile.update(
        path
        for path in current.get("hard_boundary_volatile_ignored_paths") or []
        if path not in baseline_states
        and _path_contains_segment(
            path, legacy_pruned_segments, case_sensitive=case_sensitive
        )
    )
    candidates = (
        set(current_kinds) | set(baseline_states) | legacy_boundary_volatile
    )
    baseline_head = str(session.get("baseline_head_sha") or baseline.get("head_sha") or "")
    tracked_content_delta = _tracked_paths_differing_from_baseline(
        root, baseline_head
    )
    changed: set[str] = set()
    task_states: dict[str, Any] = {}
    for path in sorted(candidates):
        before = baseline_states.get(path)
        now = current_states.get(path)
        if now is None:
            now = _file_state(root, path, kind=current_kinds.get(path, "tracked"))
        if before is None and path in legacy_boundary_volatile:
            # A legacy pruned hard-boundary path has no task-start content
            # fingerprint.  No timestamp can prove that explicit no_touch
            # content was preserved, so the deterministic boundary fails closed.
            state_changed = True
        elif before is None:
            current_kind = current_kinds.get(path, "tracked")
            state_changed = not (
                current_kind in {"staged", "unstaged"}
                and tracked_content_delta is not None
                and path not in tracked_content_delta
            )
        elif before.get("legacy_patch_fingerprint"):
            state_changed = _legacy_tracked_state_changed(
                root, path, before, baseline_head
            )
        else:
            state_changed = (
                before.get("fingerprint") != now.get("fingerprint")
                or before.get("kind") != now.get("kind")
            )
        if state_changed:
            changed.add(path)
            task_states[path] = now
    current_head = str(current.get("head_sha") or "")
    committed, committed_renames, reconciliation = _committed_delta(root, baseline_head, current_head)
    baseline_branch = str(session.get("baseline_branch") or baseline.get("branch") or "")
    current_branch = str(current.get("branch") or "")
    if not baseline_branch:
        reconciliation = "legacy_branch_unknown"
    elif baseline_branch != current_branch:
        reconciliation = "branch_changed"
    elif baseline_head != current_head and reconciliation == "divergent_diff":
        reconciliation = "divergent_history"
    for path in committed:
        changed.add(path)
        task_states[path] = _file_state(root, path, kind="committed")
    renamed = list(current.get("renamed_files") or []) + committed_renames
    payload = {
        "status": "in_scope",
        "scope_baseline_status": "available",
        "workspace_mode": "git",
        "actual_changed_files": sorted(changed),
        "task_changed_file_states": {key: task_states[key] for key in sorted(task_states)},
        "current_file_states": current_states,
        "preexisting_dirty_files": sorted(baseline.get("preexisting_dirty_files") or []),
        "baseline_file_states": dict(baseline_states),
        "preexisting_ignored_files": sorted(baseline.get("ignored_files") or []),
        "excluded_volatile_ignored_paths": sorted(set(baseline.get("excluded_volatile_ignored_paths") or []) | set(current.get("excluded_volatile_ignored_paths") or [])),
        "legacy_boundary_volatile_paths": sorted(legacy_boundary_volatile),
        "renamed_files": renamed,
        "baseline_head_sha": baseline_head,
        "current_head_sha": current_head,
        "baseline_branch": baseline_branch,
        "current_branch": current_branch,
        "head_reconciled": baseline_head != current_head
        and reconciliation == "fast_forward",
        "head_reconciliation": reconciliation,
    }
    payload["task_diff_sha256"] = sha256_value(
        {
            "files": payload["actual_changed_files"],
            "states": payload["task_changed_file_states"],
            "renames": renamed,
            "heads": [baseline_head, current_head],
        }
    )
    return payload


def calculate_target_path_diff(session: Mapping[str, Any], path: str) -> dict[str, Any]:
    normalized = normalize_repo_path(path)
    actual = calculate_actual_diff(session)
    return {
        "file": normalized,
        "changed": normalized in set(actual.get("actual_changed_files") or []),
        "current_state": (actual.get("task_changed_file_states") or {}).get(normalized),
        "task_diff_sha256": actual.get("task_diff_sha256", ""),
    }


def baseline_patch_preserved(
    baseline_state: Mapping[str, Any], current_state: Mapping[str, Any]
) -> bool:
    """Compatibility diagnostic only; never grants or denies a write."""
    return baseline_state.get("fingerprint") == current_state.get("fingerprint")
