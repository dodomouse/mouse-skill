#!/usr/bin/env python3
"""Real Git baseline, diff, and temporary Scope Session support."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import tempfile
from typing import Any, Mapping
import uuid


SESSION_ROOT_ENV = "WUYONG_SCOPE_SESSION_ROOT"
SESSION_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")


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


def _parse_porcelain(raw: bytes) -> dict[str, Any]:
    tokens = raw.split(b"\0")
    index = 0
    modified: set[str] = set()
    staged: set[str] = set()
    unstaged: set[str] = set()
    untracked: set[str] = set()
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


def _file_state(root: Path, path: str, *, untracked: bool) -> dict[str, Any]:
    if untracked:
        absolute = root / Path(*PurePosixPath(path).parts)
        if not absolute.is_file():
            return {"kind": "untracked", "fingerprint": "missing", "patch_atoms": {}}
        digest = hashlib.sha256(absolute.read_bytes()).hexdigest()
        return {
            "kind": "untracked",
            "fingerprint": digest,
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


def capture_git_snapshot(path: Path) -> dict[str, Any]:
    """Capture required Git facts without shell command composition."""

    try:
        root = repository_root(path)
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
    except GitScopeError as exc:
        return {
            "scope_baseline_status": "unavailable",
            "reason": str(exc),
            "captured_at": _now(),
        }
    dirty = sorted(set(unstaged) | set(staged) | set(untracked))
    file_states = {
        item: _file_state(root, item, untracked=item in set(untracked))
        for item in dirty
    }
    return {
        "status": "in_scope",
        "scope_baseline_status": "available",
        "repository_root": str(root),
        "head_sha": head_sha,
        "unstaged_files": sorted(set(unstaged)),
        "staged_files": sorted(set(staged)),
        "untracked_files": sorted(set(untracked)),
        "preexisting_dirty_files": dirty,
        "deleted_files": porcelain["deleted_files"],
        "renamed_files": porcelain["renamed_files"],
        "file_states": file_states,
        "case_sensitive": _case_sensitive(root),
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
    current = capture_git_snapshot(Path(str(session["repository_root"])))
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
    return {
        "status": "available",
        "head_sha": current["head_sha"],
        "modified_files": current["preexisting_dirty_files"],
        "staged_files": current["staged_files"],
        "untracked_files": current["untracked_files"],
        "deleted_files": current["deleted_files"],
        "renamed_files": current["renamed_files"],
        "actual_changed_files": sorted(task_changed),
        "repository_dirty_files": current["preexisting_dirty_files"],
        "dirty_patch_preservation": preservation,
        "current_file_states": current_states,
        "captured_at": current["captured_at"],
    }


def session_root(value: Path | None = None) -> Path:
    raw = value or (
        Path(os.environ[SESSION_ROOT_ENV])
        if os.environ.get(SESSION_ROOT_ENV)
        else Path(tempfile.gettempdir()) / "wuyong-scope-sessions"
    )
    return raw.resolve()


def _session_path(session_id: str, root: Path | None = None) -> Path:
    if not SESSION_ID_PATTERN.fullmatch(session_id):
        raise GitScopeError("invalid scope_session_id")
    return session_root(root) / f"{session_id}.json"


def save_scope_session(
    session: Mapping[str, Any],
    root: Path | None = None,
) -> None:
    path = _session_path(str(session["session_id"]), root)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(stable_json_bytes(dict(session)) + b"\n")
    try:
        os.chmod(temporary, 0o600)
    except OSError:
        pass
    os.replace(temporary, path)


def load_scope_session(
    session_id: str,
    root: Path | None = None,
    *,
    require_active: bool = True,
) -> dict[str, Any]:
    path = _session_path(session_id, root)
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


def _with_integrity(session: dict[str, Any]) -> dict[str, Any]:
    session.pop("session_integrity_sha256", None)
    session["session_integrity_sha256"] = sha256_value(session)
    return session


def create_scope_session(
    repository: Path,
    contract: Mapping[str, Any],
    root: Path | None = None,
) -> dict[str, Any]:
    baseline = capture_git_snapshot(repository)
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
    session_id = uuid.uuid4().hex
    scope_fields = {
        key: contract.get(key)
        for key in (
            "primary_goal",
            "acceptance",
            "expected_write_paths",
            "expected_write_roots",
            "no_touch",
            "authorized_dirty_files",
            "authorized_dirty_file_reason",
            "authorized_scope_expansions",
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
        "scope_baseline": baseline,
        "scope_contract": scope_fields,
        "scope_contract_sha256": sha256_value(scope_fields),
        "path_authorizations": {},
        "created_at": _now(),
        "created_by_pid": os.getpid(),
    }
    save_scope_session(_with_integrity(session), root)
    return {
        "status": "in_scope",
        "scope_baseline_status": "available",
        "scope_session_id": session_id,
        "repository_root": str(repository_path),
        "baseline_head_sha": baseline["head_sha"],
        "baseline_dirty_snapshot_hash": session["baseline_dirty_snapshot_hash"],
        "scope_contract_sha256": session["scope_contract_sha256"],
        "preexisting_dirty_files": baseline["preexisting_dirty_files"],
        "captured_at": baseline["captured_at"],
    }


def update_scope_session(session: dict[str, Any], root: Path | None = None) -> None:
    save_scope_session(_with_integrity(session), root)


def close_scope_session(session: dict[str, Any], root: Path | None = None) -> None:
    session["status"] = "closed"
    session["closed_at"] = _now()
    path = _session_path(str(session["session_id"]), root)
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    try:
        path.parent.rmdir()
    except OSError:
        pass
