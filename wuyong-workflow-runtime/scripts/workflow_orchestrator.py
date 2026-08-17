#!/usr/bin/env python3
"""Deterministic state and recovery kernel for admitted managed workflows."""

from __future__ import annotations

import argparse
import errno
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Iterator
from urllib.parse import urlparse


ITERATION_SIGNAL_THRESHOLD = 10
SAME_FAILURE_SIGNAL_THRESHOLD = 3
NO_PROGRESS_SIGNAL_THRESHOLD = 2
RECOVERY_THRESHOLD_SEMANTICS = "advisory-recovery-signals"
RECOVERY_HARD_STOP_CONDITIONS = [
    "unknown-non-idempotent-external-outcome",
    "production",
    "payment-or-external-cost",
    "credential-mutation",
    "irreversible-external-action",
    "user-defined-budget-exhausted",
]
WORKFLOW_STATE_LOCK_TIMEOUT_SECONDS = 30.0
WORKFLOW_LEASE_SECONDS = 30 * 60
MAX_CONCURRENT_AGENTS = 5
MAIN_AGENT_SLOTS = 1
MAX_CONCURRENT_WORKERS = MAX_CONCURRENT_AGENTS - MAIN_AGENT_SLOTS
SLOT_RESERVING_ASSIGNMENT_EVENTS = {
    "ready", "dispatched", "reattached", "partial", "unknown_outcome", "stale",
}
SAFE_ID = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_-]{0,126}[A-Za-z0-9])?\Z")
WINDOWS_REPARSE_ATTRIBUTE = 0x400
TERMINAL_UNIT_STATUSES = {"done", "failed", "blocked", "cancelled"}
RESULT_STATUSES = TERMINAL_UNIT_STATUSES | {"partial", "unknown_outcome"}
ASSIGNMENT_EVENTS = {
    "dispatched", "reattached", "completed", "failed", "closed",
    "cancelled", "cleaned", "stale",
}
ASSIGNMENT_EVENT_TRANSITIONS = {
    "ready": {"dispatched"},
    "dispatched": {"failed", "cancelled", "stale"},
    "reattached": {"failed", "cancelled", "stale"},
    "stale": {"reattached", "cleaned"},
    "failed": {"cleaned"},
    "cancelled": {"cleaned"},
}
FORBIDDEN_CONTRACT_FIELDS = {
    "pattern_plan", "ref_matrix_analysis", "verifier_waves",
    "synthesis_strategy", "finding_verification_policy",
}
_AUTONOMOUS_LOOP: Any | None = None


def canonical_bytes(payload: Any) -> bytes:
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_payload(payload: Any) -> str:
    return hashlib.sha256(canonical_bytes(payload)).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_autonomous_loop() -> Any:
    global _AUTONOMOUS_LOOP
    if _AUTONOMOUS_LOOP is not None:
        return _AUTONOMOUS_LOOP
    module_path = Path(__file__).resolve().with_name("autonomous_loop.py")
    spec = importlib.util.spec_from_file_location(
        "wuyong_workflow_runtime_canonical_autonomous_loop", module_path
    )
    if spec is None or spec.loader is None:
        raise ValueError(f"cannot load canonical autonomous loop: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    _AUTONOMOUS_LOOP = module
    return module


def validate_safe_id(value: Any, field: str) -> str:
    rendered = str(value or "")
    if not SAFE_ID.fullmatch(rendered):
        raise ValueError(f"{field} must be a safe filesystem identifier")
    return rendered


def is_indirect(path: Path) -> bool:
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & WINDOWS_REPARSE_ATTRIBUTE
    )


def reject_indirect_components(path: Path) -> None:
    absolute = path.absolute()
    current = Path(absolute.anchor) if absolute.anchor else Path()
    parts = absolute.parts[1:] if absolute.anchor else absolute.parts
    for part in parts:
        current = current / part
        try:
            current.lstat()
        except FileNotFoundError:
            break
        if is_indirect(current):
            raise ValueError(f"indirect path component rejected: {current}")


def ensure_direct_path(path: Path, trusted_root: Path) -> Path:
    reject_indirect_components(trusted_root)
    reject_indirect_components(path)
    trusted_root = trusted_root.resolve()
    resolved = path.resolve()
    if not is_path_within(resolved, trusted_root):
        raise ValueError(f"path escapes trusted root: {path}")
    relative = path.absolute().relative_to(trusted_root)
    current = trusted_root
    for part in relative.parts:
        current = current / part
        if current.exists() and is_indirect(current):
            raise ValueError(f"indirect path component rejected: {current}")
    return resolved


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value


def read_json_bound(
    path: Path, trusted_root: Path
) -> tuple[dict[str, Any], str, bytes]:
    path = ensure_direct_path(path, trusted_root)
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(str(path), flags)
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise ValueError(f"bound JSON input must be a regular file: {path}")
        with os.fdopen(descriptor, "rb", closefd=False) as handle:
            data = handle.read()
        after = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    ensure_direct_path(path, trusted_root)
    current = path.stat()
    identity_before = (before.st_dev, before.st_ino)
    identity_after = (after.st_dev, after.st_ino)
    identity_current = (current.st_dev, current.st_ino)
    if identity_before != identity_after or identity_after != identity_current:
        raise ValueError(f"bound JSON path identity changed while reading: {path}")
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(f"bound JSON content changed while reading: {path}")
    try:
        value = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid bound JSON input: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"JSON object required: {path}")
    return value, hashlib.sha256(data).hexdigest(), data


def _state_digest(state: dict[str, Any]) -> str:
    material = dict(state)
    material.pop("state_digest", None)
    return sha256_payload(material)


def _lease_timestamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _new_workflow_lease(
    workflow_id: str,
    run_id: str,
    implementation_root: Path,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc)
    acquired_at = _lease_timestamp(now)
    lease_id = sha256_payload(
        [workflow_id, run_id, str(implementation_root.resolve()), acquired_at]
    )
    return {
        "lease_id": lease_id,
        "holder_identity": run_id,
        "workflow_id": workflow_id,
        "run_id": run_id,
        "implementation_root": str(implementation_root.resolve()),
        "status": "active",
        "acquired_at": acquired_at,
        "updated_at": acquired_at,
        "expires_at": _lease_timestamp(now + timedelta(seconds=WORKFLOW_LEASE_SECONDS)),
    }


def _parse_lease_timestamp(value: Any, field: str) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise ValueError(f"workflow lease {field} must be a UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError as exc:
        raise ValueError(f"workflow lease {field} is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timedelta(0):
        raise ValueError(f"workflow lease {field} must be UTC")
    return parsed


def _validate_workflow_lease(
    state: dict[str, Any],
    *,
    require_active: bool = True,
) -> dict[str, Any]:
    lease = state.get("lease")
    if not isinstance(lease, dict):
        raise ValueError("workflow lease is required")
    required = {
        "lease_id", "holder_identity", "workflow_id", "run_id",
        "implementation_root", "status", "acquired_at", "updated_at", "expires_at",
    }
    if set(lease) != required:
        raise ValueError("workflow lease fields are malformed")
    workflow_id = validate_safe_id(state.get("workflow_id"), "workflow_id")
    run_id = validate_safe_id(state.get("run_id"), "run_id")
    implementation_root = Path(str(state.get("implementation_root") or "")).resolve()
    if (
        lease.get("workflow_id") != workflow_id
        or lease.get("run_id") != run_id
        or lease.get("holder_identity") != run_id
        or not isinstance(lease.get("implementation_root"), str)
        or Path(lease["implementation_root"]).resolve() != implementation_root
    ):
        raise ValueError("workflow lease identity does not match canonical workflow state")
    acquired = _parse_lease_timestamp(lease.get("acquired_at"), "acquired_at")
    updated = _parse_lease_timestamp(lease.get("updated_at"), "updated_at")
    expires = _parse_lease_timestamp(lease.get("expires_at"), "expires_at")
    if not acquired <= updated < expires:
        raise ValueError("workflow lease timestamps are not monotonic")
    expected_lease_id = sha256_payload(
        [workflow_id, run_id, str(implementation_root), lease["acquired_at"]]
    )
    if lease.get("lease_id") != expected_lease_id:
        raise ValueError("workflow lease id does not bind canonical identity")
    if lease.get("status") not in {"active", "released"}:
        raise ValueError("workflow lease status is invalid")
    if require_active:
        if lease.get("status") != "active":
            raise ValueError("workflow lease is released")
        if expires <= datetime.now(timezone.utc):
            raise ValueError("workflow lease is expired")
    return lease


def _refresh_workflow_lease(state: dict[str, Any]) -> None:
    lease = _validate_workflow_lease(state, require_active=True)
    now = datetime.now(timezone.utc)
    lease["updated_at"] = _lease_timestamp(now)
    lease["expires_at"] = _lease_timestamp(now + timedelta(seconds=WORKFLOW_LEASE_SECONDS))


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    reject_indirect_components(path.parent)
    path.parent.mkdir(parents=True, exist_ok=True)
    reject_indirect_components(path.parent)
    if path.exists() and is_indirect(path):
        raise ValueError(f"indirect state target rejected: {path}")
    parent_before = path.parent.stat()
    temporary = path.with_name(f"{path.name}.tmp-{os.getpid()}-{time.time_ns()}")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, sort_keys=True, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        parent_after = path.parent.stat()
        if (parent_before.st_dev, parent_before.st_ino) != (
            parent_after.st_dev, parent_after.st_ino
        ):
            raise ValueError(f"state parent changed before replace: {path.parent}")
        if path.exists() and is_indirect(path):
            raise ValueError(f"indirect state target rejected before replace: {path}")
        os.replace(temporary, path)
    finally:
        try:
            temporary.unlink()
        except FileNotFoundError:
            pass


def _validate_state_lock_descriptor(lock_path: Path, descriptor: int) -> None:
    """Reject indirect, foreign, broadly writable, or multiply-linked locks."""

    path_lstat = lock_path.lstat()
    descriptor_stat = os.fstat(descriptor)
    if (
        stat.S_ISLNK(path_lstat.st_mode)
        or bool(getattr(path_lstat, "st_file_attributes", 0) & WINDOWS_REPARSE_ATTRIBUTE)
        or not stat.S_ISREG(descriptor_stat.st_mode)
    ):
        raise ValueError(f"workflow state lock is indirect or non-regular: {lock_path}")
    path_stat = lock_path.stat()
    if (path_stat.st_dev, path_stat.st_ino) != (
        descriptor_stat.st_dev, descriptor_stat.st_ino
    ):
        raise ValueError(f"workflow state lock path changed during open: {lock_path}")
    if descriptor_stat.st_nlink != 1:
        raise ValueError(f"workflow state lock must have exactly one link: {lock_path}")
    if os.name != "nt":
        if descriptor_stat.st_uid != os.geteuid():
            raise ValueError(f"workflow state lock owner mismatch: {lock_path}")
        if stat.S_IMODE(descriptor_stat.st_mode) & 0o022:
            raise ValueError(f"workflow state lock is writable by others: {lock_path}")


def _open_state_lock(lock_path: Path) -> int:
    try:
        if is_indirect(lock_path):
            raise ValueError(f"workflow state lock is indirect or non-regular: {lock_path}")
    except FileNotFoundError:
        pass
    flags = os.O_RDWR | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(str(lock_path), flags | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        descriptor = os.open(str(lock_path), flags)
    try:
        _validate_state_lock_descriptor(lock_path, descriptor)
        return descriptor
    except BaseException:
        os.close(descriptor)
        raise


@contextmanager
def state_lock(state_path: Path) -> Iterator[None]:
    lock_path = state_path.with_name(f"{state_path.name}.update.lock")
    if not lock_path.parent.is_dir():
        raise ValueError(f"state lock parent is missing: {lock_path.parent}")
    reject_indirect_components(lock_path.parent)
    descriptor = _open_state_lock(lock_path)
    deadline = time.monotonic() + WORKFLOW_STATE_LOCK_TIMEOUT_SECONDS
    acquired = False
    try:
        _validate_state_lock_descriptor(lock_path, descriptor)
        if os.fstat(descriptor).st_size == 0:
            os.write(descriptor, b"\0")
            os.fsync(descriptor)
        while not acquired:
            try:
                os.lseek(descriptor, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                acquired = True
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"workflow state lock timeout: {lock_path}") from exc
                time.sleep(0.01)
        _validate_state_lock_descriptor(lock_path, descriptor)
        owner = {
            "pid": os.getpid(),
            "acquired_at": time.time(),
            "owner_token": f"{os.getpid()}-{time.time_ns()}",
        }
        encoded = json.dumps(owner, sort_keys=True).encode("utf-8")
        os.lseek(descriptor, 0, os.SEEK_SET)
        os.write(descriptor, encoded)
        os.ftruncate(descriptor, len(encoded))
        os.fsync(descriptor)
        yield
    finally:
        if acquired:
            try:
                os.lseek(descriptor, 0, os.SEEK_SET)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(descriptor, msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(descriptor, fcntl.LOCK_UN)
            finally:
                os.close(descriptor)
        else:
            os.close(descriptor)


def artifact_integrity_issues(
    state_path: Path, state: dict[str, Any]
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    contract_path = Path(str(state.get("contract_path") or ""))
    if not contract_path.is_file():
        issues.append({"code": "contract_missing", "path": str(contract_path)})
    elif sha256_file(contract_path) != state.get("contract_sha256"):
        issues.append({"code": "contract_digest_mismatch", "path": str(contract_path)})
    for identifier, result_path in state.get("results", {}).items():
        path = Path(str(result_path))
        expected = str(state.get("result_sha256", {}).get(identifier) or "")
        if not path.is_file():
            issues.append(
                {"code": "result_missing", "work_unit_id": identifier, "path": str(path), "expected_sha256": expected}
            )
        else:
            actual = sha256_file(path)
            if not expected or actual != expected:
                issues.append(
                    {
                        "code": "result_digest_mismatch",
                        "work_unit_id": identifier,
                        "path": str(path),
                        "expected_sha256": expected,
                        "actual_sha256": actual,
                    }
                )
    recovery = state.get("bounded_recovery", {})
    bounded_path = str(recovery.get("state_path") or "")
    if bounded_path:
        path = Path(bounded_path)
        expected = str(recovery.get("state_sha256") or "")
        if not path.is_file():
            issues.append({"code": "bounded_state_missing", "path": str(path), "expected_sha256": expected})
        else:
            actual = sha256_file(path)
            if not expected or actual != expected:
                issues.append(
                    {"code": "bounded_state_digest_mismatch", "path": str(path), "expected_sha256": expected, "actual_sha256": actual}
                )
    for identifier, binding in state.get("reconciliations", {}).items():
        path = Path(str(binding.get("receipt_path") or ""))
        expected = str(binding.get("receipt_sha256") or "")
        if not path.is_file():
            issues.append(
                {"code": "reconciliation_receipt_missing", "work_unit_id": identifier, "path": str(path), "expected_sha256": expected}
            )
        else:
            actual = sha256_file(path)
            if not expected or actual != expected:
                issues.append(
                    {
                        "code": "reconciliation_receipt_digest_mismatch",
                        "work_unit_id": identifier,
                        "path": str(path),
                        "expected_sha256": expected,
                        "actual_sha256": actual,
                    }
                )
    return issues


def load_state(
    state_path: Path,
    *,
    validate_artifacts: bool = True,
    allow_inactive_lease: bool = False,
) -> dict[str, Any]:
    state = load_json(state_path)
    expected = str(state.get("state_digest") or "")
    if not expected or expected != _state_digest(state):
        raise ValueError("workflow state digest mismatch")
    implementation_root = Path(str(state.get("implementation_root") or "")).resolve()
    runtime_root = Path(str(state.get("runtime_root") or "")).resolve()
    artifact_root = (implementation_root / "codex_artifact").resolve()
    if not is_path_within(artifact_root, implementation_root):
        raise ValueError("project artifact root resolves outside implementation root")
    if not is_path_within(runtime_root, artifact_root):
        raise ValueError("runtime root is outside project artifact root")
    ensure_direct_path(runtime_root, implementation_root)
    ensure_direct_path(state_path, runtime_root)
    workflow_id = validate_safe_id(state.get("workflow_id"), "workflow_id")
    run_id = validate_safe_id(state.get("run_id"), "run_id")
    _validate_workflow_lease(state, require_active=not allow_inactive_lease)
    canonical = runtime_root / "runs" / run_id / "workflows" / workflow_id / "workflow-state.json"
    if state_path.resolve() != canonical.resolve():
        raise ValueError("workflow state path is not canonical")
    contract_path = Path(str(state.get("contract_path") or ""))
    if not is_path_within(contract_path, implementation_root):
        raise ValueError("workflow contract is outside implementation root")
    ensure_direct_path(contract_path, implementation_root)
    for identifier, result_path in state.get("results", {}).items():
        validate_safe_id(identifier, "result work_unit_id")
        canonical_result = state_path.parent / "worker-results" / f"{identifier}.json"
        if Path(str(result_path)).resolve() != canonical_result.resolve():
            raise ValueError("worker result path is not canonical")
        ensure_direct_path(canonical_result, runtime_root)
    bounded_path = str(state.get("bounded_recovery", {}).get("state_path") or "")
    if bounded_path:
        bounded_file = ensure_direct_path(Path(bounded_path), runtime_root)
    for identifier, binding in state.get("reconciliations", {}).items():
        validate_safe_id(identifier, "reconciliation work_unit_id")
        if not isinstance(binding, dict):
            raise ValueError("reconciliation binding must be an object")
        receipt_path = state_path.parent / "reconciliations" / f"{identifier}.json"
        if Path(str(binding.get("receipt_path") or "")).resolve() != receipt_path.resolve():
            raise ValueError("reconciliation receipt path is not canonical")
        ensure_direct_path(receipt_path, runtime_root)
    if validate_artifacts:
        issues = artifact_integrity_issues(state_path, state)
        if issues:
            first = issues[0]
            messages = {
                "result_missing": "worker result integrity mismatch",
                "result_digest_mismatch": "worker result integrity mismatch",
                "bounded_state_missing": "bounded recovery state integrity mismatch",
                "bounded_state_digest_mismatch": "bounded recovery state integrity mismatch",
                "reconciliation_receipt_missing": "reconciliation receipt integrity mismatch",
                "reconciliation_receipt_digest_mismatch": "reconciliation receipt integrity mismatch",
                "contract_missing": "workflow contract integrity mismatch",
                "contract_digest_mismatch": "workflow contract integrity mismatch",
            }
            raise ValueError(messages.get(first["code"], "workflow artifact integrity mismatch"))
    return state


def save_state(
    state_path: Path,
    state: dict[str, Any],
    *,
    expected_revision: int,
) -> dict[str, Any]:
    current_revision = int(state.get("revision", 0))
    if current_revision != expected_revision:
        raise ValueError(
            f"CAS revision mismatch: expected={expected_revision} actual={current_revision}"
        )
    state["revision"] = current_revision + 1
    state["updated_at_ns"] = time.time_ns()
    _refresh_workflow_lease(state)
    state["state_digest"] = _state_digest(state)
    write_json_atomic(state_path, state)
    return state


def reacquire_workflow_lease(
    state_path: Path,
    expected_revision: int,
) -> dict[str, Any]:
    """CAS-bound recovery for an expired/released canonical workflow lease."""

    baseline = load_state(
        state_path, validate_artifacts=False, allow_inactive_lease=True
    )
    if int(baseline.get("revision", 0)) != expected_revision:
        raise ValueError(
            f"CAS revision mismatch: expected={expected_revision} "
            f"actual={int(baseline.get('revision', 0))}"
        )
    baseline_lease = _validate_workflow_lease(baseline, require_active=False)
    baseline_expired = (
        _parse_lease_timestamp(baseline_lease["expires_at"], "expires_at")
        <= datetime.now(timezone.utc)
    )
    if baseline_lease["status"] == "active" and not baseline_expired:
        raise ValueError("workflow lease is still active")
    with state_lock(state_path):
        state = load_state(
            state_path, validate_artifacts=False, allow_inactive_lease=True
        )
        revision = int(state.get("revision", 0))
        if revision != expected_revision:
            raise ValueError(
                f"CAS revision mismatch: expected={expected_revision} actual={revision}"
            )
        lease = _validate_workflow_lease(state, require_active=False)
        expired = (
            _parse_lease_timestamp(lease["expires_at"], "expires_at")
            <= datetime.now(timezone.utc)
        )
        if lease["status"] == "active" and not expired:
            raise ValueError("workflow lease is still active")
        state["lease"] = _new_workflow_lease(
            validate_safe_id(state.get("workflow_id"), "workflow_id"),
            validate_safe_id(state.get("run_id"), "run_id"),
            Path(str(state.get("implementation_root") or "")),
        )
        save_state(state_path, state, expected_revision=revision)
    return {
        "status": "workflow_lease_reacquired",
        "workflow_state": str(state_path),
        "revision": expected_revision + 1,
        "lease": state["lease"],
    }


@contextmanager
def mutate_state(
    state_path: Path,
    expected_revision: int,
    *,
    validate_artifacts: bool = True,
) -> Iterator[dict[str, Any]]:
    # Validate the caller-supplied state path and CAS token before creating the
    # lock file.  The state is read again under the lock, so this preflight does
    # not replace the authoritative in-lock validation.
    # The pre-lock read establishes the trusted runtime root, canonical state
    # path, lease and CAS revision. Artifact integrity is authoritative only
    # for the in-lock read below; hashing every bound artifact twice in one
    # transaction adds no consistency guarantee.
    baseline = load_state(state_path, validate_artifacts=False)
    baseline_revision = int(baseline.get("revision", 0))
    if baseline_revision != expected_revision:
        raise ValueError(
            f"CAS revision mismatch: expected={expected_revision} actual={baseline_revision}"
        )
    with state_lock(state_path):
        state = load_state(state_path, validate_artifacts=validate_artifacts)
        revision = int(state.get("revision", 0))
        if revision != expected_revision:
            raise ValueError(
                f"CAS revision mismatch: expected={expected_revision} actual={revision}"
            )
        yield state
        if state.pop("_abort_transaction", False):
            return
        save_state(state_path, state, expected_revision=revision)


def abort_transaction(state: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    state["_abort_transaction"] = True
    return payload


def string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def nonempty(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, (str, list, dict, tuple, set)):
        return bool(value)
    return True


def is_path_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def local_artifact_path(link: str, runtime_root: Path) -> Path | None:
    parsed = urlparse(link)
    if parsed.scheme in {"http", "https"}:
        return None
    if parsed.scheme:
        raise ValueError(f"unsupported artifact link scheme: {parsed.scheme}")
    candidate = Path(link)
    if not candidate.is_absolute():
        candidate = runtime_root / candidate
    candidate = candidate.resolve()
    if not is_path_within(candidate, runtime_root):
        raise ValueError(f"artifact link escapes runtime root: {link}")
    return candidate


def normalize_repo_path(value: Any) -> str:
    rendered = str(value or "").strip()
    if (
        not rendered
        or "\x00" in rendered
        or "\\" in rendered
        or "//" in rendered
        or re.match(r"^[A-Za-z][A-Za-z0-9+.-]*:", rendered)
    ):
        raise ValueError(f"unsafe repository path: {value!r}")
    path = PurePosixPath(rendered)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError(f"unsafe repository path: {value!r}")
    return path.as_posix()


def paths_overlap(left: str, right: str) -> bool:
    left_path = PurePosixPath(left)
    right_path = PurePosixPath(right)
    return left_path == right_path or left_path in right_path.parents or right_path in left_path.parents


def unit_id(unit: dict[str, Any]) -> str:
    return str(unit.get("work_unit_id") or unit.get("id") or "").strip()


def _cycle_errors(units: list[dict[str, Any]]) -> list[str]:
    graph = {unit_id(unit): string_list(unit.get("depends_on")) for unit in units}
    visiting: set[str] = set()
    visited: set[str] = set()
    errors: list[str] = []

    def visit(node: str) -> None:
        if node in visited:
            return
        if node in visiting:
            errors.append(f"dependency cycle includes {node}")
            return
        visiting.add(node)
        for dependency in graph.get(node, []):
            visit(dependency)
        visiting.remove(node)
        visited.add(node)

    for node in graph:
        visit(node)
    return errors


def validate_contract_data(contract: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for key in (
        "workflow_id", "admission_id", "primary_goal", "primary_output",
        "allowed_reads", "allowed_writes", "allowed_files", "no_touch",
        "work_units",
    ):
        if key not in contract:
            errors.append(f"missing {key}")
    for key in sorted(FORBIDDEN_CONTRACT_FIELDS & set(contract)):
        errors.append(f"retired contract field: {key}")
    try:
        validate_safe_id(contract.get("workflow_id"), "workflow_id")
    except ValueError as exc:
        errors.append(str(exc))
    if contract.get("source_run_id"):
        try:
            validate_safe_id(contract.get("source_run_id"), "source_run_id")
        except ValueError as exc:
            errors.append(str(exc))
    if contract.get("auto_commit_policy", "forbidden") != "forbidden":
        errors.append("auto_commit_policy must be forbidden")
    if contract.get("auto_push_policy", "forbidden") != "forbidden":
        errors.append("auto_push_policy must be forbidden")
    for key in ("max_iterations", "same_failure_limit", "no_progress_limit"):
        if key in contract:
            value = contract[key]
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                errors.append(f"{key} must be a positive advisory threshold")
    if "user_iteration_budget" in contract:
        value = contract["user_iteration_budget"]
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, int) or value < 1
        ):
            errors.append("user_iteration_budget must be a positive integer")
    if (
        "threshold_semantics" in contract
        and contract["threshold_semantics"] != RECOVERY_THRESHOLD_SEMANTICS
    ):
        errors.append("threshold_semantics must be advisory-recovery-signals")
    if (
        "hard_stop_conditions" in contract
        and contract["hard_stop_conditions"] != RECOVERY_HARD_STOP_CONDITIONS
    ):
        errors.append("hard_stop_conditions must match canonical true-risk boundaries")
    units = contract.get("work_units")
    if not isinstance(units, list) or not units:
        return errors + ["work_units must be a non-empty list"]
    authorized_paths: list[str] = []
    no_touch_paths: list[str] = []
    for key in ("allowed_reads", "allowed_writes", "allowed_files"):
        for path in string_list(contract.get(key)):
            try:
                authorized_paths.append(normalize_repo_path(path))
            except ValueError as exc:
                errors.append(f"{key}: {exc}")
    for path in string_list(contract.get("no_touch")):
        try:
            no_touch_paths.append(normalize_repo_path(path))
        except ValueError as exc:
            errors.append(f"no_touch: {exc}")
    known: set[str] = set()
    for index, raw in enumerate(units):
        if not isinstance(raw, dict):
            errors.append(f"work_units[{index}] must be an object")
            continue
        identifier = unit_id(raw)
        if not identifier:
            errors.append(f"work_units[{index}] missing work_unit_id")
        elif identifier in known:
            errors.append(f"duplicate work_unit_id: {identifier}")
        else:
            try:
                validate_safe_id(identifier, f"work_units[{index}].work_unit_id")
            except ValueError as exc:
                errors.append(str(exc))
        known.add(identifier)
        if "role" in raw:
            errors.append(f"work_units[{index}] contains retired role field")
        for key in (
            "depends_on", "allowed_paths", "acceptance", "verification",
            "ownership", "budget",
        ):
            if key not in raw:
                errors.append(f"work_units[{index}] missing {key}")
            elif key != "depends_on" and not nonempty(raw.get(key)):
                errors.append(f"work_units[{index}] {key} must be non-empty")
        for path in string_list(raw.get("allowed_paths")):
            try:
                normalized = normalize_repo_path(path)
                if not any(
                    normalized == allowed or PurePosixPath(allowed) in PurePosixPath(normalized).parents
                    for allowed in authorized_paths
                ):
                    errors.append(
                        f"work_units[{index}] allowed path is outside admission scope: {normalized}"
                    )
                if any(paths_overlap(normalized, blocked) for blocked in no_touch_paths):
                    errors.append(
                        f"work_units[{index}] allowed path overlaps no_touch: {normalized}"
                    )
            except ValueError as exc:
                errors.append(str(exc))
    for raw in units:
        if not isinstance(raw, dict):
            continue
        for dependency in string_list(raw.get("depends_on")):
            if dependency not in known:
                errors.append(f"{unit_id(raw)} has unknown dependency {dependency}")
    errors.extend(_cycle_errors([item for item in units if isinstance(item, dict)]))
    return errors


def validate_contract(path: Path) -> dict[str, Any]:
    contract = load_json(path)
    errors = validate_contract_data(contract)
    return {
        "status": "OK" if not errors else "FAIL",
        "workflow_id": str(contract.get("workflow_id") or ""),
        "work_unit_count": len(contract.get("work_units") or []),
        "recovery_signals": {
            "max_iterations": int(contract.get("max_iterations", ITERATION_SIGNAL_THRESHOLD)),
            "same_failure_limit": int(contract.get("same_failure_limit", SAME_FAILURE_SIGNAL_THRESHOLD)),
            "no_progress_limit": int(contract.get("no_progress_limit", NO_PROGRESS_SIGNAL_THRESHOLD)),
            "threshold_semantics": RECOVERY_THRESHOLD_SEMANTICS,
        },
        "validation_errors": errors,
    }


def _normalized_units(contract: dict[str, Any]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for raw in contract["work_units"]:
        normalized.append(
            {
                "work_unit_id": unit_id(raw),
                "depends_on": string_list(raw.get("depends_on")),
                "allowed_paths": [normalize_repo_path(path) for path in string_list(raw.get("allowed_paths"))],
                "acceptance": raw.get("acceptance"),
                "verification": raw.get("verification"),
                "ownership": raw.get("ownership"),
                "budget": raw.get("budget"),
                "resource_class": str(raw.get("resource_class") or "default"),
            }
        )
    return normalized


def initialize_runtime(
    contract_path: Path,
    implementation_root: Path,
    runtime_root: Path,
) -> dict[str, Any]:
    implementation_input = implementation_root.absolute()
    if implementation_input.exists() and is_indirect(implementation_input):
        return {"status": "FAIL", "error_code": "indirect_implementation_root"}
    implementation_root = implementation_root.resolve()
    runtime_root = runtime_root.resolve()
    artifact_root = (implementation_root / "codex_artifact").resolve()
    if not is_path_within(artifact_root, implementation_root):
        return {"status": "FAIL", "error_code": "indirect_project_artifact_root"}
    if not is_path_within(runtime_root, artifact_root):
        return {
            "status": "FAIL",
            "error_code": "runtime_root_outside_project_artifact_root",
            "required_root": str(artifact_root),
        }
    try:
        ensure_direct_path(runtime_root, implementation_root)
    except ValueError as exc:
        return {"status": "FAIL", "error_code": "indirect_runtime_root", "message": str(exc)}
    try:
        contract_path = ensure_direct_path(contract_path, implementation_root)
        contract, contract_sha256, _contract_bytes = read_json_bound(
            contract_path, implementation_root
        )
    except (OSError, ValueError) as exc:
        return {"status": "FAIL", "error_code": "contract_read_failed", "message": str(exc)}
    errors = validate_contract_data(contract)
    if errors:
        return {"status": "FAIL", "error_code": "invalid_contract", "validation_errors": errors}
    workflow_id = validate_safe_id(contract["workflow_id"], "workflow_id")
    run_id = validate_safe_id(
        contract.get("source_run_id") or f"run-{sha256_payload([workflow_id, contract['admission_id']])[:12]}",
        "run_id",
    )
    state_path = runtime_root / "runs" / run_id / "workflows" / workflow_id / "workflow-state.json"
    units = _normalized_units(contract)
    state: dict[str, Any] = {
        "schema_version": "gpt56-runtime-v1",
        "workflow_id": workflow_id,
        "run_id": run_id,
        "admission_id": str(contract["admission_id"]),
        "status": "initialized",
        "contract_path": str(contract_path.resolve()),
        "contract_sha256": contract_sha256,
        "implementation_root": str(implementation_root.resolve()),
        "runtime_root": str(runtime_root.resolve()),
        "work_units": units,
        "work_unit_states": {unit["work_unit_id"]: "pending" for unit in units},
        "assignments": {},
        "results": {},
        "result_sha256": {},
        "unknown_outcomes": {},
        "reconciliations": {},
        "evidence_ledger": [],
        "artifact_links": [],
        "snapshot_binding": contract.get("snapshot_binding") if isinstance(contract.get("snapshot_binding"), dict) else {},
        "bounded_recovery": {
            "engine": "autonomous_loop.py",
            "state_path": "",
            "state_sha256": "",
            "max_iterations": int(contract.get("max_iterations", ITERATION_SIGNAL_THRESHOLD)),
            "same_failure_limit": int(contract.get("same_failure_limit", SAME_FAILURE_SIGNAL_THRESHOLD)),
            "no_progress_limit": int(contract.get("no_progress_limit", NO_PROGRESS_SIGNAL_THRESHOLD)),
            "threshold_semantics": RECOVERY_THRESHOLD_SEMANTICS,
            "user_iteration_budget": contract.get("user_iteration_budget"),
            "hard_stop_conditions": list(RECOVERY_HARD_STOP_CONDITIONS),
        },
        "revision": 0,
        "created_at_ns": time.time_ns(),
        "updated_at_ns": time.time_ns(),
    }
    state["lease"] = _new_workflow_lease(workflow_id, run_id, implementation_root)
    state["state_digest"] = _state_digest(state)
    # This parent is derived only from the validated project-local runtime root
    # and safe run/workflow identifiers.  Revalidate every created component
    # before opening the lock or state file.
    state_path.parent.mkdir(parents=True, exist_ok=True)
    ensure_direct_path(state_path.parent, implementation_root)
    try:
        _, stable_contract_sha256, _ = read_json_bound(
            contract_path, implementation_root
        )
    except (OSError, ValueError) as exc:
        return {"status": "FAIL", "error_code": "contract_read_failed", "message": str(exc)}
    if stable_contract_sha256 != contract_sha256:
        return {"status": "FAIL", "error_code": "contract_changed_during_initialization"}
    with state_lock(state_path):
        if state_path.exists():
            return {"status": "FAIL", "error_code": "workflow_state_exists", "workflow_state": str(state_path)}
        write_json_atomic(state_path, state)
    return {
        "status": "runtime_initialized",
        "workflow_state": str(state_path),
        "workflow_id": workflow_id,
        "run_id": run_id,
        "recovery_signals": {
            "max_iterations": state["bounded_recovery"]["max_iterations"],
            "same_failure_limit": state["bounded_recovery"]["same_failure_limit"],
            "no_progress_limit": state["bounded_recovery"]["no_progress_limit"],
            "threshold_semantics": RECOVERY_THRESHOLD_SEMANTICS,
        },
    }


def _unit_map(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {unit_id(unit): unit for unit in state.get("work_units", []) if isinstance(unit, dict)}


def _reserved_worker_slots(state: dict[str, Any], exclude: str = "") -> int:
    return sum(
        1
        for identifier, assignment in state.get("assignments", {}).items()
        if identifier != exclude
        and isinstance(assignment, dict)
        and assignment.get("event") in SLOT_RESERVING_ASSIGNMENT_EVENTS
    )


def _active_paths(state: dict[str, Any], exclude: str = "") -> list[str]:
    units = _unit_map(state)
    active: list[str] = []
    for identifier, assignment in state.get("assignments", {}).items():
        if identifier == exclude or not isinstance(assignment, dict):
            continue
        if assignment.get("event") in SLOT_RESERVING_ASSIGNMENT_EVENTS:
            active.extend(string_list(units.get(identifier, {}).get("allowed_paths")))
    return active


def ready_work_units(state: dict[str, Any]) -> list[dict[str, Any]]:
    units = _unit_map(state)
    ready: list[dict[str, Any]] = []
    selected_paths = _active_paths(state)
    for identifier in sorted(units):
        unit = units[identifier]
        if state.get("work_unit_states", {}).get(identifier) != "pending":
            continue
        if any(state.get("work_unit_states", {}).get(dep) != "done" for dep in unit.get("depends_on", [])):
            continue
        paths = string_list(unit.get("allowed_paths"))
        if any(paths_overlap(path, active) for path in paths for active in selected_paths):
            continue
        ready.append(unit)
        selected_paths.extend(paths)
    return ready


def prepare_worker_dispatch(state_path: Path, expected_revision: int) -> dict[str, Any]:
    with mutate_state(state_path, expected_revision) as state:
        reserved_worker_slots = _reserved_worker_slots(state)
        if reserved_worker_slots > MAX_CONCURRENT_WORKERS:
            return abort_transaction(
                state,
                {"status": "FAIL", "error_code": "agent_concurrency_invariant_violated"},
            )
        available_worker_slots = max(
            0, MAX_CONCURRENT_WORKERS - reserved_worker_slots
        )
        if available_worker_slots == 0:
            return abort_transaction(
                state,
                {
                    "status": "dispatch_capacity_reached",
                    "workflow_state": str(state_path),
                    "dispatch_records": [],
                    "max_concurrent_agents": MAX_CONCURRENT_AGENTS,
                    "max_concurrent_workers": MAX_CONCURRENT_WORKERS,
                    "reserved_worker_slots": reserved_worker_slots,
                    "available_worker_slots": 0,
                },
            )
        ready = ready_work_units(state)[:available_worker_slots]
        if not ready:
            return abort_transaction(
                state,
                {
                    "status": "dispatch_empty",
                    "workflow_state": str(state_path),
                    "dispatch_records": [],
                },
            )
        records: list[dict[str, Any]] = []
        for unit in ready:
            identifier = unit["work_unit_id"]
            assignment_id = f"asg-{sha256_payload([state['workflow_id'], identifier, state['revision']])[:16]}"
            record = {
                "workflow_id": state["workflow_id"],
                "run_id": state["run_id"],
                "work_unit_id": identifier,
                "assignment_id": assignment_id,
                "depends_on": unit["depends_on"],
                "allowed_paths": unit["allowed_paths"],
                "acceptance": unit["acceptance"],
                "verification": unit["verification"],
                "ownership": unit["ownership"],
                "budget": unit["budget"],
                "worker_commit_allowed": False,
                "worker_push_allowed": False,
            }
            state["assignments"][identifier] = {**record, "event": "ready"}
            state["work_unit_states"][identifier] = "ready"
            records.append(record)
        state["status"] = "dispatch_ready" if records else state["status"]
    return {
        "status": "dispatch_ready",
        "workflow_state": str(state_path),
        "dispatch_records": records,
        "max_concurrent_agents": MAX_CONCURRENT_AGENTS,
        "max_concurrent_workers": MAX_CONCURRENT_WORKERS,
        "reserved_worker_slots": reserved_worker_slots + len(records),
        "available_worker_slots": available_worker_slots - len(records),
    }


def record_assignment_event(
    state_path: Path,
    *,
    expected_revision: int,
    event: str,
    work_unit_id: str,
    assignment_id: str,
    runtime_agent_id: str,
    spawn_call_id: str,
) -> dict[str, Any]:
    if event not in ASSIGNMENT_EVENTS:
        return {"status": "FAIL", "error_code": "invalid_assignment_event"}
    if bool(runtime_agent_id) == bool(spawn_call_id):
        return {"status": "FAIL", "error_code": "worker_identity_must_be_strict_xor"}
    with mutate_state(state_path, expected_revision) as state:
        assignment = state.get("assignments", {}).get(work_unit_id)
        if not isinstance(assignment, dict) or assignment.get("assignment_id") != assignment_id:
            return abort_transaction(state, {"status": "FAIL", "error_code": "assignment_binding_mismatch"})
        existing_identity = assignment.get("runtime_agent_id") or assignment.get("spawn_call_id")
        incoming_identity = runtime_agent_id or spawn_call_id
        if existing_identity and existing_identity != incoming_identity:
            return abort_transaction(state, {"status": "FAIL", "error_code": "worker_identity_immutable"})
        if assignment.get("runtime_agent_id") and spawn_call_id:
            return abort_transaction(state, {"status": "FAIL", "error_code": "worker_identity_kind_immutable"})
        if assignment.get("spawn_call_id") and runtime_agent_id:
            return abort_transaction(state, {"status": "FAIL", "error_code": "worker_identity_kind_immutable"})
        previous_event = str(assignment.get("event") or "")
        current_unit_state = str(state.get("work_unit_states", {}).get(work_unit_id) or "")
        expected_unit_state = {
            "ready": "ready",
            "dispatched": "running",
            "reattached": "running",
            "stale": "stale",
            "failed": "failed",
            "cancelled": "cancelled",
        }.get(previous_event)
        if previous_event == event:
            if expected_unit_state is not None and current_unit_state != expected_unit_state:
                return abort_transaction(
                    state,
                    {"status": "FAIL", "error_code": "assignment_state_mismatch"},
                )
            return abort_transaction(
                state,
                {
                    "status": "assignment_event_recorded",
                    "work_unit_id": work_unit_id,
                    "event": event,
                    "idempotent": True,
                },
            )
        if event not in ASSIGNMENT_EVENT_TRANSITIONS.get(previous_event, set()):
            return abort_transaction(
                state,
                {
                    "status": "FAIL",
                    "error_code": "invalid_assignment_transition",
                    "message": f"{previous_event}->{event}",
                },
            )
        if expected_unit_state is not None and current_unit_state != expected_unit_state:
            return abort_transaction(
                state,
                {"status": "FAIL", "error_code": "assignment_state_mismatch"},
            )
        if event == "dispatched" and work_unit_id in state.get("results", {}):
            return abort_transaction(
                state,
                {"status": "FAIL", "error_code": "work_unit_already_completed"},
            )
        if event in {"dispatched", "reattached"}:
            if _reserved_worker_slots(state, exclude=work_unit_id) >= MAX_CONCURRENT_WORKERS:
                return abort_transaction(
                    state,
                    {"status": "FAIL", "error_code": "agent_concurrency_limit"},
                )
            for other_id, other in state.get("assignments", {}).items():
                if other_id == work_unit_id or not isinstance(other, dict):
                    continue
                if other.get("event") not in SLOT_RESERVING_ASSIGNMENT_EVENTS:
                    continue
                other_identity = other.get("runtime_agent_id") or other.get("spawn_call_id")
                if other_identity and other_identity == incoming_identity:
                    return abort_transaction(
                        state,
                        {"status": "FAIL", "error_code": "worker_identity_already_inflight"},
                    )
        assignment.update(
            {
                "event": event,
                "runtime_agent_id": runtime_agent_id,
                "spawn_call_id": spawn_call_id,
                "event_at_ns": time.time_ns(),
            }
        )
        if event in {"dispatched", "reattached"}:
            state["work_unit_states"][work_unit_id] = "running"
        elif event in {"failed", "cancelled", "stale"}:
            state["work_unit_states"][work_unit_id] = event
    return {
        "status": "assignment_event_recorded",
        "work_unit_id": work_unit_id,
        "event": event,
        "idempotent": False,
    }


def ingest_worker_result(state_path: Path, result_path: Path, expected_revision: int) -> dict[str, Any]:
    # This read only resolves the trusted runtime root. mutate_state performs
    # the authoritative artifact validation under the state lock.
    baseline = load_state(state_path, validate_artifacts=False)
    try:
        result_path = ensure_direct_path(result_path, Path(baseline["runtime_root"]))
    except ValueError as exc:
        return {"status": "FAIL", "error_code": "result_path_out_of_bounds", "message": str(exc)}
    try:
        result, _result_input_sha256, _result_input_bytes = read_json_bound(
            result_path, Path(baseline["runtime_root"])
        )
    except (OSError, ValueError) as exc:
        return {"status": "FAIL", "error_code": "result_read_failed", "message": str(exc)}
    identifier = str(result.get("work_unit_id") or "")
    status = str(result.get("status") or "")
    if status not in RESULT_STATUSES:
        return {"status": "FAIL", "error_code": "invalid_result_status"}
    if status == "unknown_outcome" and not result.get("process_identity"):
        return {"status": "FAIL", "error_code": "unknown_outcome_process_identity_required"}
    if result.get("commit_performed") is True or result.get("push_performed") is True:
        return {"status": "FAIL", "error_code": "worker_publish_forbidden"}
    runtime_agent_id = str(result.get("runtime_agent_id") or "")
    spawn_call_id = str(result.get("spawn_call_id") or "")
    if bool(runtime_agent_id) == bool(spawn_call_id):
        return {"status": "FAIL", "error_code": "worker_identity_must_be_strict_xor"}
    with mutate_state(state_path, expected_revision) as state:
        assignment = state.get("assignments", {}).get(identifier)
        if not isinstance(assignment, dict):
            return abort_transaction(state, {"status": "FAIL", "error_code": "unknown_assignment"})
        if result.get("assignment_id") != assignment.get("assignment_id"):
            return abort_transaction(state, {"status": "FAIL", "error_code": "assignment_binding_mismatch"})
        expected_identity = assignment.get("runtime_agent_id") or assignment.get("spawn_call_id")
        actual_identity = runtime_agent_id or spawn_call_id
        assignment_event = str(assignment.get("event") or "")
        unit_state = str(state.get("work_unit_states", {}).get(identifier) or "")
        active_assignment = (
            assignment_event in {"dispatched", "reattached"} and unit_state == "running"
        )
        continuing_partial = (
            assignment_event == "partial"
            and unit_state == "partial"
            and identifier in state.get("results", {})
        )
        if not expected_identity or not (active_assignment or continuing_partial):
            return abort_transaction(
                state,
                {"status": "FAIL", "error_code": "assignment_identity_not_bound"},
            )
        if continuing_partial and status not in TERMINAL_UNIT_STATUSES | {"unknown_outcome"}:
            return abort_transaction(
                state,
                {"status": "FAIL", "error_code": "invalid_partial_result_transition"},
            )
        if expected_identity and actual_identity != expected_identity:
            return abort_transaction(state, {"status": "FAIL", "error_code": "worker_identity_mismatch"})
        if assignment.get("runtime_agent_id") and spawn_call_id:
            return abort_transaction(state, {"status": "FAIL", "error_code": "worker_identity_kind_mismatch"})
        if assignment.get("spawn_call_id") and runtime_agent_id:
            return abort_transaction(state, {"status": "FAIL", "error_code": "worker_identity_kind_mismatch"})
        links = string_list(result.get("artifact_links")) + string_list(result.get("evidence_links"))
        runtime_root = Path(state["runtime_root"])
        try:
            for link in links:
                local_artifact_path(link, runtime_root)
        except ValueError as exc:
            return abort_transaction(state, {"status": "FAIL", "error_code": "artifact_link_out_of_bounds", "message": str(exc)})
        stored = state_path.parent / "worker-results" / f"{identifier}.json"
        try:
            write_json_atomic(stored, result)
        except ValueError as exc:
            return abort_transaction(
                state,
                {"status": "FAIL", "error_code": "artifact_storage_unsafe", "message": str(exc)},
            )
        state["results"][identifier] = str(stored)
        state["result_sha256"][identifier] = sha256_file(stored)
        state["work_unit_states"][identifier] = status
        state["artifact_links"] = sorted(set(string_list(state.get("artifact_links")) + links))
        if status == "unknown_outcome":
            state["unknown_outcomes"][identifier] = {
                "result_path": str(stored),
                "process_identity": result.get("process_identity"),
                "recorded_at_ns": time.time_ns(),
            }
        assignment["event"] = "completed" if status == "done" else status
        state["status"] = "results_pending" if any(
            value not in TERMINAL_UNIT_STATUSES for value in state["work_unit_states"].values()
        ) else "results_reconciled"
    return {"status": "worker_result_ingested", "work_unit_id": identifier, "result_status": status}


def reconcile_unknown_outcome(state_path: Path, reconciliation_path: Path, expected_revision: int) -> dict[str, Any]:
    # This read only resolves the trusted runtime root. mutate_state performs
    # the authoritative artifact validation under the state lock.
    baseline = load_state(state_path, validate_artifacts=False)
    try:
        reconciliation_path = ensure_direct_path(
            reconciliation_path, Path(baseline["runtime_root"])
        )
    except ValueError as exc:
        return {"status": "FAIL", "error_code": "reconciliation_path_out_of_bounds", "message": str(exc)}
    try:
        reconciliation, reconciliation_sha256, _ = read_json_bound(
            reconciliation_path, Path(baseline["runtime_root"])
        )
    except (OSError, ValueError) as exc:
        return {"status": "FAIL", "error_code": "reconciliation_read_failed", "message": str(exc)}
    identifier = str(reconciliation.get("work_unit_id") or "")
    outcome = str(reconciliation.get("outcome") or "")
    if outcome not in {"done", "failed", "blocked"}:
        return {"status": "FAIL", "error_code": "invalid_reconciled_outcome"}
    if not reconciliation.get("process_identity") or not string_list(reconciliation.get("evidence_links")):
        return {"status": "FAIL", "error_code": "reconciliation_evidence_required"}
    with mutate_state(state_path, expected_revision) as state:
        unknown = state.get("unknown_outcomes", {}).get(identifier)
        if not isinstance(unknown, dict):
            return abort_transaction(state, {"status": "FAIL", "error_code": "unknown_outcome_not_found"})
        if unknown.get("process_identity") != reconciliation.get("process_identity"):
            return abort_transaction(state, {"status": "FAIL", "error_code": "process_identity_mismatch"})
        try:
            for link in string_list(reconciliation["evidence_links"]):
                local_artifact_path(link, Path(state["runtime_root"]))
        except ValueError as exc:
            return abort_transaction(state, {"status": "FAIL", "error_code": "artifact_link_out_of_bounds", "message": str(exc)})
        assignment = state.get("assignments", {}).get(identifier)
        if not isinstance(assignment, dict):
            return abort_transaction(state, {"status": "FAIL", "error_code": "unknown_assignment"})
        result_path = Path(str(unknown.get("result_path") or ""))
        expected_result_path = state_path.parent / "worker-results" / f"{identifier}.json"
        if result_path.resolve() != expected_result_path.resolve() or not result_path.is_file():
            return abort_transaction(state, {"status": "FAIL", "error_code": "unknown_result_binding_invalid"})
        original_result = load_json(result_path)
        evidence_links = sorted(
            set(
                string_list(original_result.get("evidence_links"))
                + string_list(original_result.get("artifact_links"))
                + string_list(reconciliation["evidence_links"])
            )
        )
        receipt = {
            "schema_version": "gpt56-reconciliation-v1",
            "workflow_id": state["workflow_id"],
            "run_id": state["run_id"],
            "work_unit_id": identifier,
            "assignment_id": assignment.get("assignment_id"),
            "process_identity": reconciliation["process_identity"],
            "outcome": outcome,
            "evidence_links": string_list(reconciliation["evidence_links"]),
            "source_reconciliation_sha256": reconciliation_sha256,
            "source_result_sha256": state["result_sha256"][identifier],
            "reconciled_at_ns": time.time_ns(),
        }
        receipt_path = state_path.parent / "reconciliations" / f"{identifier}.json"
        try:
            write_json_atomic(receipt_path, receipt)
            receipt_sha256 = sha256_file(receipt_path)
        except ValueError as exc:
            return abort_transaction(
                state,
                {"status": "FAIL", "error_code": "reconciliation_storage_unsafe", "message": str(exc)},
            )
        state["work_unit_states"][identifier] = outcome
        receipt_link = receipt_path.relative_to(Path(state["runtime_root"])).as_posix()
        state["artifact_links"] = sorted(
            set(string_list(state.get("artifact_links")) + evidence_links + [receipt_link])
        )
        state["reconciliations"][identifier] = {
            "receipt_path": str(receipt_path),
            "receipt_sha256": receipt_sha256,
            "outcome": outcome,
            "process_identity": reconciliation["process_identity"],
        }
        assignment["event"] = "completed" if outcome == "done" else outcome
        assignment["event_at_ns"] = time.time_ns()
        del state["unknown_outcomes"][identifier]
        state["status"] = "results_reconciled" if all(
            value in TERMINAL_UNIT_STATUSES
            for value in state["work_unit_states"].values()
        ) else "results_pending"
    return {
        "status": "unknown_outcome_reconciled",
        "work_unit_id": identifier,
        "outcome": outcome,
        "reconciliation_receipt_path": str(receipt_path),
        "reconciliation_receipt_sha256": receipt_sha256,
    }


def build_path_conflict_matrix(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    units = list(_unit_map(state).values())
    conflicts: list[dict[str, Any]] = []
    for index, left in enumerate(units):
        for right in units[index + 1 :]:
            overlaps = sorted(
                {f"{a} <> {b}" for a in left["allowed_paths"] for b in right["allowed_paths"] if paths_overlap(a, b)}
            )
            if overlaps:
                conflicts.append(
                    {
                        "left_work_unit_id": left["work_unit_id"],
                        "right_work_unit_id": right["work_unit_id"],
                        "overlaps": overlaps,
                        "requires_serialization": True,
                    }
                )
    return {"status": "path_conflicts_checked", "conflicts": conflicts}


def build_evidence_ledger(state_path: Path, expected_revision: int) -> dict[str, Any]:
    with mutate_state(state_path, expected_revision) as state:
        entries: list[dict[str, Any]] = []
        for identifier, result_path in sorted(state.get("results", {}).items()):
            result = load_json(Path(result_path))
            reconciliation = state.get("reconciliations", {}).get(identifier, {})
            effective_status = reconciliation.get("outcome") or result.get("status")
            for link in sorted(set(string_list(result.get("artifact_links")) + string_list(result.get("evidence_links")))):
                entries.append(
                    {
                        "work_unit_id": identifier,
                        "source_result": result_path,
                        "artifact_link": link,
                        "result_status": effective_status,
                        "original_result_status": result.get("status"),
                    }
                )
        for identifier, binding in sorted(state.get("reconciliations", {}).items()):
            entries.append(
                {
                    "work_unit_id": identifier,
                    "source_reconciliation": binding["receipt_path"],
                    "artifact_link": Path(binding["receipt_path"]).relative_to(
                        Path(state["runtime_root"])
                    ).as_posix(),
                    "result_status": binding["outcome"],
                    "evidence_kind": "unknown-outcome-reconciliation",
                }
            )
        state["evidence_ledger"] = entries
        ledger_path = state_path.parent / "evidence-ledger.json"
        write_json_atomic(ledger_path, {"entries": entries, "workflow_id": state["workflow_id"]})
        state["evidence_ledger_path"] = str(ledger_path)
    return {"status": "evidence_ledger_built", "evidence_ledger_path": str(ledger_path), "entry_count": len(entries)}


def bind_bounded_recovery_state(state_path: Path, bounded_state_path: Path, expected_revision: int) -> dict[str, Any]:
    with mutate_state(
        state_path, expected_revision, validate_artifacts=False
    ) as state:
        blocking_issues = [
            issue
            for issue in artifact_integrity_issues(state_path, state)
            if issue["code"]
            not in {"bounded_state_missing", "bounded_state_digest_mismatch"}
        ]
        if blocking_issues:
            return abort_transaction(
                state,
                {
                    "status": "FAIL",
                    "error_code": "workflow_artifact_integrity_blocked",
                    "issues": blocking_issues,
                },
            )
        try:
            bounded_state_path = ensure_direct_path(
                bounded_state_path, Path(state["runtime_root"])
            )
        except ValueError as exc:
            return abort_transaction(state, {"status": "FAIL", "error_code": "bounded_recovery_path_out_of_bounds", "message": str(exc)})
        try:
            bounded_input, digest, bounded_bytes = read_json_bound(
                bounded_state_path, Path(state["runtime_root"])
            )
            descriptor, snapshot_name = tempfile.mkstemp(
                prefix=".bounded-bind-",
                suffix=".json",
                dir=str(Path(state["runtime_root"])),
            )
            try:
                with os.fdopen(descriptor, "wb") as handle:
                    handle.write(bounded_bytes)
                    handle.flush()
                    os.fsync(handle.fileno())
                loop = canonical_autonomous_loop()
                bounded = loop.load_loop_state(
                    Path(snapshot_name), Path(state["runtime_root"])
                )
            finally:
                try:
                    Path(snapshot_name).unlink()
                except FileNotFoundError:
                    pass
            schema_path = Path(__file__).resolve().parents[1] / "templates" / "autonomous-loop-state.schema.json"
            schema_errors = loop.validate_loop_state(bounded, schema_path)
            if schema_errors:
                return abort_transaction(
                    state,
                    {
                        "status": "FAIL",
                        "error_code": "invalid_bounded_recovery_state",
                        "validation_errors": schema_errors,
                    },
                )
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            return abort_transaction(
                state,
                {"status": "FAIL", "error_code": "invalid_bounded_recovery_state", "message": str(exc)},
            )
        policy = bounded.get("policy")
        if bounded.get("schema_version") != "2.0" or not isinstance(policy, dict):
            return abort_transaction(state, {"status": "FAIL", "error_code": "invalid_bounded_recovery_state"})
        if policy.get("threshold_semantics") != RECOVERY_THRESHOLD_SEMANTICS:
            return abort_transaction(state, {"status": "FAIL", "error_code": "bounded_recovery_semantics_mismatch"})
        if policy.get("hard_stop_conditions") != RECOVERY_HARD_STOP_CONDITIONS:
            return abort_transaction(state, {"status": "FAIL", "error_code": "bounded_recovery_hard_stop_mismatch"})
        if bounded != bounded_input:
            return abort_transaction(
                state, {"status": "FAIL", "error_code": "bounded_recovery_snapshot_normalized"}
            )
        try:
            _, stable_digest, _ = read_json_bound(
                bounded_state_path, Path(state["runtime_root"])
            )
        except (OSError, ValueError) as exc:
            return abort_transaction(
                state,
                {"status": "FAIL", "error_code": "bounded_recovery_changed_during_validation", "message": str(exc)},
            )
        if stable_digest != digest:
            return abort_transaction(
                state, {"status": "FAIL", "error_code": "bounded_recovery_changed_during_validation"}
            )
        admission_signature = str(
            bounded.get("admission_receipt", {}).get("authority_signature") or ""
        )
        seal = bounded.get("runtime_state_seal") or {}
        generation = int(seal.get("generation", 0))
        transition_signature = str(seal.get("authority_signature") or "")
        existing = state["bounded_recovery"]
        if existing.get("loop_id"):
            if Path(str(existing.get("state_path") or "")).resolve() != bounded_state_path.resolve():
                return abort_transaction(
                    state, {"status": "FAIL", "error_code": "bounded_recovery_path_immutable"}
                )
            if (
                existing.get("loop_id") != bounded.get("loop_id")
                or existing.get("admission_authority_signature") != admission_signature
            ):
                return abort_transaction(
                    state, {"status": "FAIL", "error_code": "bounded_recovery_identity_mismatch"}
                )
            old_generation = int(existing.get("runtime_generation", 0))
            old_signature = str(existing.get("runtime_authority_signature") or "")
            chain = bounded.get("transition_chain") or []
            if generation < old_generation or old_generation < 1 or len(chain) < old_generation:
                return abort_transaction(
                    state, {"status": "FAIL", "error_code": "bounded_recovery_non_monotonic"}
                )
            ancestor_signature = str(chain[old_generation - 1].get("authority_signature") or "")
            if ancestor_signature != old_signature:
                return abort_transaction(
                    state, {"status": "FAIL", "error_code": "bounded_recovery_history_mismatch"}
                )
            if digest != existing.get("state_sha256") and generation == old_generation:
                return abort_transaction(
                    state, {"status": "FAIL", "error_code": "bounded_recovery_non_monotonic"}
                )
        state["bounded_recovery"].update(
            {
                "state_path": str(bounded_state_path.resolve()),
                "state_sha256": digest,
                "loop_id": str(bounded.get("loop_id") or ""),
                "status": str(bounded.get("status") or ""),
                "admission_authority_signature": admission_signature,
                "runtime_generation": generation,
                "runtime_authority_signature": transition_signature,
                "max_iterations": int(policy["max_iterations"]),
                "same_failure_limit": int(policy["same_failure_limit"]),
                "no_progress_limit": int(policy["no_progress_limit"]),
                "threshold_semantics": RECOVERY_THRESHOLD_SEMANTICS,
                "user_iteration_budget": policy.get("user_iteration_budget"),
                "hard_stop_conditions": list(RECOVERY_HARD_STOP_CONDITIONS),
            }
        )
    return {
        "status": "bounded_recovery_bound",
        "bounded_recovery_state": str(bounded_state_path.resolve()),
        "state_sha256": digest,
        "recovery_signals": {
            "max_iterations": int(policy["max_iterations"]),
            "same_failure_limit": int(policy["same_failure_limit"]),
            "no_progress_limit": int(policy["no_progress_limit"]),
            "threshold_semantics": RECOVERY_THRESHOLD_SEMANTICS,
        },
    }


def bounded_recovery_status(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path, validate_artifacts=False)
    binding = state.get("bounded_recovery", {})
    bound_path = str(binding.get("state_path") or "")
    if not bound_path:
        return {"status": "bounded_recovery_unbound", "binding": binding}
    bounded_path = Path(bound_path)
    if not bounded_path.is_file():
        return {"status": "FAIL", "error_code": "bounded_recovery_binding_missing"}
    if sha256_file(bounded_path) != binding.get("state_sha256"):
        return {"status": "FAIL", "error_code": "bounded_recovery_binding_drift"}
    try:
        bounded = canonical_autonomous_loop().load_loop_state(
            bounded_path, Path(state["runtime_root"])
        )
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"status": "FAIL", "error_code": "invalid_bounded_recovery_state", "message": str(exc)}
    return {
        "status": "bounded_recovery_status",
        "loop_id": bounded.get("loop_id"),
        "loop_status": bounded.get("status"),
        "attempt_count": len(bounded.get("attempts") or []),
        "policy": bounded.get("policy"),
        "state_sha256": binding.get("state_sha256"),
    }


def workflow_status(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    return {
        "status": "workflow_status",
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "workflow_status": state["status"],
        "revision": state["revision"],
        "state_digest": state["state_digest"],
        "work_unit_states": state["work_unit_states"],
        "unknown_outcomes": sorted(state.get("unknown_outcomes", {})),
        "bounded_recovery": state["bounded_recovery"],
        "snapshot_binding": state.get("snapshot_binding", {}),
        "lease": state.get("lease", {}),
    }


def _next_action_from_state(state: dict[str, Any]) -> str:
    if state.get("unknown_outcomes"):
        action = "reconcile_unknown_outcome"
    elif any(value == "stale" for value in state["work_unit_states"].values()):
        action = "reconcile_stale_assignment"
    elif ready_work_units(state) and _reserved_worker_slots(state) < MAX_CONCURRENT_WORKERS:
        action = "prepare_worker_dispatch"
    elif any(value in {"ready", "running", "partial"} for value in state["work_unit_states"].values()):
        action = "await_worker_results"
    elif all(value == "done" for value in state["work_unit_states"].values()):
        action = "verification_gate"
    elif state.get("bounded_recovery", {}).get("state_path"):
        action = "bounded_recovery_engine"
    else:
        action = "blocked"
    return action


def next_action(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    return {"status": "next_action_ready", "next_action": _next_action_from_state(state)}


def result_intake_manifest(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    return {
        "status": "result_intake_manifest_ready",
        "workflow_id": state["workflow_id"],
        "required_fields": [
            "work_unit_id", "assignment_id", "runtime_agent_id or spawn_call_id",
            "status", "artifact_links or evidence_links",
        ],
        "allowed_statuses": sorted(RESULT_STATUSES),
        "assignments": state["assignments"],
    }


def host_delegation_packet(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    reserved_worker_slots = _reserved_worker_slots(state)
    if reserved_worker_slots > MAX_CONCURRENT_WORKERS:
        raise ValueError("agent concurrency invariant violated")
    available_worker_slots = max(0, MAX_CONCURRENT_WORKERS - reserved_worker_slots)
    return {
        "status": "host_delegation_packet_ready",
        "workflow_id": state["workflow_id"],
        "dispatch_records": [
            assignment for assignment in state["assignments"].values()
            if isinstance(assignment, dict) and assignment.get("event") == "ready"
        ],
        "parallelism_objective": "minimize_wall_clock_time",
        "parallelize_safe_overlap": True,
        "max_concurrent_agents": MAX_CONCURRENT_AGENTS,
        "main_agent_slots": MAIN_AGENT_SLOTS,
        "max_concurrent_workers": MAX_CONCURRENT_WORKERS,
        "reserved_worker_slots": reserved_worker_slots,
        "available_worker_slots": available_worker_slots,
        "reservation_scope": "current_workflow_only",
        "host_spawn_budget_policy": (
            "min(packet_ready_records,5-host_live_task_tree_agents)"
        ),
        "includes_main_agent": True,
        "nested_spawn_counts_toward_limit": True,
        "host_must_enforce_task_tree_limit": True,
        "serialize_only_when_required": True,
        "shared_write_paths_require_serialization": True,
        "host_without_delegation_falls_back_to_single_agent": True,
        "worker_result_is_not_completion_evidence": True,
        "worker_must_not_commit_or_push": True,
    }


def build_artifact_index(state_path: Path, expected_revision: int) -> dict[str, Any]:
    with mutate_state(state_path, expected_revision) as state:
        entries: list[dict[str, Any]] = []
        runtime_root = Path(state["runtime_root"])
        for link in sorted(set(string_list(state.get("artifact_links")))):
            try:
                candidate = local_artifact_path(link, runtime_root)
            except ValueError as exc:
                return abort_transaction(state, {"status": "FAIL", "error_code": "artifact_link_out_of_bounds", "message": str(exc)})
            if candidate is None:
                entries.append({"link": link, "kind": "external", "local_read": False})
                continue
            entry: dict[str, Any] = {"link": link, "kind": "local", "exists": False}
            if candidate.is_file():
                entry.update({"exists": True, "size": candidate.stat().st_size, "sha256": sha256_file(candidate)})
            entries.append(entry)
        index_path = state_path.parent / "artifact-index.json"
        write_json_atomic(index_path, {"workflow_id": state["workflow_id"], "entries": entries})
        state["artifact_index_path"] = str(index_path)
    return {"status": "artifact_index_built", "artifact_index_path": str(index_path), "entry_count": len(entries)}


def export_resume_packet(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    packet = {
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "workflow_state": str(state_path),
        "revision": state["revision"],
        "state_digest": state["state_digest"],
        "snapshot_binding": state.get("snapshot_binding", {}),
        "next_action": _next_action_from_state(state),
        "artifact_links": state.get("artifact_links", []),
        "lease": state.get("lease", {}),
    }
    packet_path = state_path.parent / "resume-packet.json"
    write_json_atomic(packet_path, packet)
    return {"status": "resume_packet_ready", "resume_packet_path": str(packet_path), **packet}


def export_checkpoint_summary(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path)
    summary = {
        "workflow_id": state["workflow_id"],
        "run_id": state["run_id"],
        "revision": state["revision"],
        "state_digest": state["state_digest"],
        "work_unit_states": state["work_unit_states"],
        "bounded_recovery": state["bounded_recovery"],
        "snapshot_binding": state.get("snapshot_binding", {}),
        "artifact_links": state.get("artifact_links", []),
        "lease": state.get("lease", {}),
    }
    path = state_path.parent / "checkpoint-summary.json"
    write_json_atomic(path, summary)
    return {"status": "checkpoint_summary_ready", "checkpoint_summary_path": str(path)}


def audit_workflow(state_path: Path) -> dict[str, Any]:
    state = load_state(state_path, validate_artifacts=False)
    problems: list[str] = []
    recovery = state["bounded_recovery"]
    for key in ("max_iterations", "same_failure_limit", "no_progress_limit"):
        value = recovery.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            problems.append(f"{key} invalid")
    if recovery.get("threshold_semantics") != RECOVERY_THRESHOLD_SEMANTICS:
        problems.append("recovery threshold semantics drift")
    if recovery.get("hard_stop_conditions") != RECOVERY_HARD_STOP_CONDITIONS:
        problems.append("recovery hard-stop conditions drift")
    integrity_issues = artifact_integrity_issues(state_path, state)
    problems.extend(issue["code"] for issue in integrity_issues)
    return {
        "status": "workflow_audited",
        "audit_status": "pass" if not problems else "blocked",
        "problems": problems,
        "integrity_issues": integrity_issues,
    }


def repair_workflow_state(state_path: Path, mode: str, expected_revision: int | None = None) -> dict[str, Any]:
    state = load_state(state_path, validate_artifacts=False)
    if mode == "apply" and expected_revision is None:
        return {"status": "FAIL", "error_code": "expected_revision_required"}
    if mode == "apply" and int(state.get("revision", 0)) != expected_revision:
        return {
            "status": "FAIL",
            "error_code": "cas_revision_mismatch",
            "expected_revision": expected_revision,
            "actual_revision": int(state.get("revision", 0)),
        }
    integrity_issues = artifact_integrity_issues(state_path, state)
    repairable = [
        issue
        for issue in integrity_issues
        if issue["code"] in {"result_missing", "result_digest_mismatch"}
    ]
    blocking = [issue for issue in integrity_issues if issue not in repairable]
    repairs = [
        f"quarantine untrusted result binding {issue['work_unit_id']} ({issue['code']})"
        for issue in repairable
    ]
    if blocking:
        return {
            "status": "FAIL",
            "error_code": "nonrepairable_artifact_integrity_issue",
            "integrity_issues": blocking,
            "repairs": repairs,
        }
    if mode == "apply" and repairs:
        with mutate_state(
            state_path, expected_revision, validate_artifacts=False
        ) as mutable:
            current_issues = artifact_integrity_issues(state_path, mutable)
            current_blocking = [
                issue
                for issue in current_issues
                if issue["code"] not in {"result_missing", "result_digest_mismatch"}
            ]
            if current_blocking:
                return abort_transaction(
                    mutable,
                    {
                        "status": "FAIL",
                        "error_code": "nonrepairable_artifact_integrity_issue",
                        "integrity_issues": current_blocking,
                    },
                )
            for issue in current_issues:
                if issue["code"] not in {"result_missing", "result_digest_mismatch"}:
                    continue
                identifier = issue["work_unit_id"]
                mutable.setdefault("repair_history", []).append(
                    {
                        "repair_kind": "quarantine-untrusted-worker-result",
                        "work_unit_id": identifier,
                        "integrity_issue": issue,
                        "repaired_at_ns": time.time_ns(),
                        "completion_claim": "unverified",
                    }
                )
                mutable["results"].pop(identifier, None)
                mutable.get("result_sha256", {}).pop(identifier, None)
                mutable["work_unit_states"][identifier] = "unknown_outcome"
                assignment = mutable.get("assignments", {}).get(identifier)
                if isinstance(assignment, dict):
                    assignment["event"] = "stale"
                    assignment["event_at_ns"] = time.time_ns()
            mutable["status"] = "blocked"
    return {
        "status": "workflow_repaired" if mode == "apply" else "workflow_repair_ready",
        "repairs": repairs,
        "completion_claim": "unverified" if repairs else "unchanged",
    }


CLI_SUCCESS = {
    "OK", "runtime_initialized", "dispatch_ready", "dispatch_empty", "dispatch_capacity_reached", "assignment_event_recorded",
    "worker_result_ingested", "unknown_outcome_reconciled", "path_conflicts_checked",
    "evidence_ledger_built", "bounded_recovery_bound", "bounded_recovery_unbound",
    "bounded_recovery_status", "workflow_status",
    "next_action_ready", "result_intake_manifest_ready", "host_delegation_packet_ready",
    "artifact_index_built", "resume_packet_ready", "checkpoint_summary_ready",
    "workflow_audited", "workflow_repair_ready", "workflow_repaired",
    "workflow_lease_reacquired",
}


def emit(payload: dict[str, Any], output_format: str) -> int:
    if output_format == "json":
        print(json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2))
    else:
        print(payload.get("status", "UNKNOWN"))
    return 0 if payload.get("status") in CLI_SUCCESS else 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--format" in argv:
        index = argv.index("--format")
        if index + 1 < len(argv):
            value = argv[index + 1]
            del argv[index : index + 2]
            argv = ["--format", value, *argv]
    parser = argparse.ArgumentParser(prog="workflow_orchestrator.py")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    sub = parser.add_subparsers(dest="command", required=True)

    validate = sub.add_parser("validate-contract")
    validate.add_argument("--contract", required=True)
    initialize = sub.add_parser("initialize-runtime")
    initialize.add_argument("--contract", required=True)
    initialize.add_argument("--implementation-root", required=True)
    initialize.add_argument("--runtime-root", required=True)
    for name in (
        "export-host-delegation-packet", "export-result-intake-manifest",
        "status", "next-action", "build-path-conflict-matrix",
        "bounded-recovery-status", "audit-workflow", "export-resume-packet",
        "export-checkpoint-summary",
    ):
        command = sub.add_parser(name)
        command.add_argument("--workflow-state", required=True)
    for name in ("prepare-worker-dispatch", "build-evidence-ledger", "build-artifact-index"):
        command = sub.add_parser(name)
        command.add_argument("--workflow-state", required=True)
        command.add_argument("--expected-revision", type=int, required=True)
    assignment = sub.add_parser("record-worker-assignment-event")
    assignment.add_argument("--workflow-state", required=True)
    assignment.add_argument("--expected-revision", type=int, required=True)
    assignment.add_argument("--event", choices=sorted(ASSIGNMENT_EVENTS), required=True)
    assignment.add_argument("--work-unit-id", required=True)
    assignment.add_argument("--assignment-id", required=True)
    assignment.add_argument("--runtime-agent-id", default="")
    assignment.add_argument("--spawn-call-id", default="")
    ingest = sub.add_parser("ingest-worker-result")
    ingest.add_argument("--workflow-state", required=True)
    ingest.add_argument("--expected-revision", type=int, required=True)
    ingest.add_argument("--result", required=True)
    reconcile = sub.add_parser("reconcile-unknown-outcome")
    reconcile.add_argument("--workflow-state", required=True)
    reconcile.add_argument("--expected-revision", type=int, required=True)
    reconcile.add_argument("--reconciliation", required=True)
    bind_recovery = sub.add_parser("bind-bounded-recovery-state")
    bind_recovery.add_argument("--workflow-state", required=True)
    bind_recovery.add_argument("--expected-revision", type=int, required=True)
    bind_recovery.add_argument("--bounded-recovery-state", required=True)
    repair = sub.add_parser("repair-workflow-state")
    repair.add_argument("--workflow-state", required=True)
    repair.add_argument("--expected-revision", type=int, required=True)
    repair.add_argument("--mode", choices=("dry-run", "apply"), required=True)
    reacquire = sub.add_parser("reacquire-lease")
    reacquire.add_argument("--workflow-state", required=True)
    reacquire.add_argument("--expected-revision", type=int, required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "validate-contract":
            payload = validate_contract(Path(args.contract))
        elif args.command == "initialize-runtime":
            payload = initialize_runtime(Path(args.contract), Path(args.implementation_root), Path(args.runtime_root))
        elif args.command == "prepare-worker-dispatch":
            payload = prepare_worker_dispatch(Path(args.workflow_state), args.expected_revision)
        elif args.command == "export-host-delegation-packet":
            payload = host_delegation_packet(Path(args.workflow_state))
        elif args.command == "export-result-intake-manifest":
            payload = result_intake_manifest(Path(args.workflow_state))
        elif args.command == "status":
            payload = workflow_status(Path(args.workflow_state))
        elif args.command == "next-action":
            payload = next_action(Path(args.workflow_state))
        elif args.command == "record-worker-assignment-event":
            payload = record_assignment_event(
                Path(args.workflow_state), event=args.event,
                expected_revision=args.expected_revision,
                work_unit_id=args.work_unit_id, assignment_id=args.assignment_id,
                runtime_agent_id=args.runtime_agent_id, spawn_call_id=args.spawn_call_id,
            )
        elif args.command == "ingest-worker-result":
            payload = ingest_worker_result(Path(args.workflow_state), Path(args.result), args.expected_revision)
        elif args.command == "reconcile-unknown-outcome":
            payload = reconcile_unknown_outcome(Path(args.workflow_state), Path(args.reconciliation), args.expected_revision)
        elif args.command == "build-path-conflict-matrix":
            payload = build_path_conflict_matrix(Path(args.workflow_state))
        elif args.command == "build-evidence-ledger":
            payload = build_evidence_ledger(Path(args.workflow_state), args.expected_revision)
        elif args.command == "bind-bounded-recovery-state":
            payload = bind_bounded_recovery_state(Path(args.workflow_state), Path(args.bounded_recovery_state), args.expected_revision)
        elif args.command == "bounded-recovery-status":
            payload = bounded_recovery_status(Path(args.workflow_state))
        elif args.command == "build-artifact-index":
            payload = build_artifact_index(Path(args.workflow_state), args.expected_revision)
        elif args.command == "audit-workflow":
            payload = audit_workflow(Path(args.workflow_state))
        elif args.command == "export-resume-packet":
            payload = export_resume_packet(Path(args.workflow_state))
        elif args.command == "export-checkpoint-summary":
            payload = export_checkpoint_summary(Path(args.workflow_state))
        elif args.command == "repair-workflow-state":
            payload = repair_workflow_state(Path(args.workflow_state), args.mode, args.expected_revision)
        elif args.command == "reacquire-lease":
            payload = reacquire_workflow_lease(Path(args.workflow_state), args.expected_revision)
        else:
            payload = {"status": "FAIL", "error_code": "unknown_command"}
    except TimeoutError as exc:
        payload = {
            "status": "FAIL",
            "error_code": "workflow_state_lock_timeout",
            "message": str(exc),
            "recoverability": "retry-same-operation",
        }
    except Exception as exc:
        payload = {"status": "FAIL", "error_code": "workflow_orchestrator_exception", "message": str(exc)}
    return emit(payload, args.format)


if __name__ == "__main__":
    raise SystemExit(main())
