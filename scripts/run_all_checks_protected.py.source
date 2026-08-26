#!/usr/bin/env python3
"""Run the canonical healthcheck with a SafeNet-compatible bytecode environment.

This launcher owns no general healthcheck selection or execution logic. It
creates an unguessable cache root outside the repository, disables implicit
bytecode writes, and delegates the original arguments to the fixed protected
plan bootstrap. The bootstrap keeps ``run_all_checks.py`` as the sole runner
and installs only the repository-owned bounded extension after plan parity is
verified.

The setup phase invokes no child or plugin code. Protection against an active
same-identity actor replacing the directory between ``mkdir`` and the first
identity read is intentionally outside this compatibility launcher's threat
model. After identity capture, replacement is detected and fails closed.
Normal and child-failure exits are cleaned deterministically. Recovery can
remove the fixed owner path or a directly relocated same-identity child of the
fixed temp root; deeper or escaped relocations remain ownership-ambiguous and
are preserved instead of triggering an uncontrolled recursive scan.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
from typing import Callable, Iterator, Mapping, Sequence


ROOT = Path(__file__).resolve().parent.parent
CANONICAL_HEALTHCHECK = ROOT / "scripts" / "run_all_checks.py"
EFFECTIVE_PROTECTED_HEALTHCHECK = ROOT / "scripts" / "run_all_checks_effective_protected.py"
PREFIX_STEM = "wuyong-tracked-pycache-"
PYCACHE_LEAF = "pycache"
INFRASTRUCTURE_ERROR = 2
SYNC_SOURCE = ROOT / "scripts" / "sync_protected_healthcheck_runtime.py.source"


def load_runtime_sync():
    loader = importlib.machinery.SourceFileLoader(
        "protected_healthcheck_launcher_sync",
        str(SYNC_SOURCE),
    )
    spec = importlib.util.spec_from_loader(loader.name, loader)
    if spec is None:
        raise RuntimeError(f"cannot load protected healthcheck runtime sync: {SYNC_SOURCE}")
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def _is_within(candidate: Path, root: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def _is_indirect(path: Path) -> bool:
    return path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction())


def _validated_nonce(value: str | None) -> str:
    nonce = value or f"{os.getpid()}-{secrets.token_hex(12)}"
    allowed = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
    if not nonce or len(nonce) > 96 or any(char not in allowed for char in nonce):
        raise ValueError("nonce must contain only ASCII letters, digits, '-' or '_'")
    return nonce


def _path_identity(path: Path) -> tuple[int, int]:
    observed = path.stat(follow_symlinks=False)
    return int(observed.st_dev), int(observed.st_ino)


def _directory_suitable(path: Path) -> bool:
    try:
        if not os.path.lexists(path) or _is_indirect(path) or not path.is_dir():
            return False
        if os.name == "nt":
            return True
        observed = path.stat(follow_symlinks=False)
        return observed.st_uid == os.geteuid() and not (stat.S_IMODE(observed.st_mode) & 0o077)
    except OSError:
        return False


def _find_identity(parent: Path, identity: tuple[int, int]) -> Path | None:
    for candidate in parent.iterdir():
        try:
            if not _is_indirect(candidate) and _path_identity(candidate) == identity:
                return candidate
        except OSError:
            continue
    return None


def _make_directory(path: Path) -> tuple[int, int]:
    path.mkdir(mode=0o700)
    identity: tuple[int, int] | None = None
    try:
        identity = _path_identity(path)
        if not _directory_suitable(path):
            raise PermissionError(f"cache directory verification failed: {path}")
        return identity
    except BaseException as exc:
        candidate = _find_identity(path.parent, identity) if identity is not None else path
        if candidate is not None and os.path.lexists(candidate) and not _is_indirect(candidate):
            try:
                candidate.rmdir()
            except OSError as cleanup_exc:
                raise RuntimeError(f"{exc}; empty cache directory rollback failed: {cleanup_exc}") from exc
        raise


@dataclass(frozen=True)
class _CacheClaim:
    temp_root: Path
    owner_root: Path
    prefix: Path
    owner_identity: tuple[int, int]
    prefix_identity: tuple[int, int]


def _claim_matches(path: Path, identity: tuple[int, int]) -> bool:
    try:
        return _directory_suitable(path) and _path_identity(path) == identity
    except OSError:
        return False


def _remove_claimed_root(claim: _CacheClaim, candidate: Path) -> None:
    if not _claim_matches(candidate, claim.owner_identity):
        raise RuntimeError(f"protected-source cache ownership changed: {candidate}")
    shutil.rmtree(candidate)
    if os.path.lexists(candidate):
        raise RuntimeError(f"protected-source cache cleanup did not complete: {candidate}")


def _create_cache_claim(temp_root: Path, nonce: str) -> _CacheClaim:
    owner_root = temp_root / f"{PREFIX_STEM}{nonce}"
    if os.path.lexists(owner_root):
        raise FileExistsError(owner_root)
    owner_identity = _make_directory(owner_root)
    prefix = owner_root / PYCACHE_LEAF
    try:
        prefix_identity = _make_directory(prefix)
        if not _claim_matches(owner_root, owner_identity):
            raise RuntimeError(f"protected-source cache owner changed during setup: {owner_root}")
        return _CacheClaim(
            temp_root=temp_root,
            owner_root=owner_root,
            prefix=prefix,
            owner_identity=owner_identity,
            prefix_identity=prefix_identity,
        )
    except BaseException as exc:
        candidate = owner_root if _claim_matches(owner_root, owner_identity) else _find_identity(temp_root, owner_identity)
        if candidate is not None:
            try:
                provisional = _CacheClaim(temp_root, owner_root, prefix, owner_identity, (-1, -1))
                _remove_claimed_root(provisional, candidate)
            except BaseException as cleanup_exc:
                raise RuntimeError(f"{exc}; cache setup rollback failed: {cleanup_exc}") from exc
        raise


def _cleanup_cache_claim(claim: _CacheClaim) -> None:
    expected_owner_valid = _claim_matches(claim.owner_root, claim.owner_identity)
    prefix_valid = expected_owner_valid and _claim_matches(claim.prefix, claim.prefix_identity)
    candidate = claim.owner_root if expected_owner_valid else _find_identity(claim.temp_root, claim.owner_identity)
    if candidate is not None:
        _remove_claimed_root(claim, candidate)
    if not expected_owner_valid:
        raise RuntimeError(f"protected-source cache owner identity changed: {claim.owner_root}")
    if not prefix_valid:
        raise RuntimeError(f"protected-source cache prefix was tampered: {claim.prefix}")


@contextmanager
def protected_source_env(
    base_env: Mapping[str, str],
    *,
    temp_root: Path | None = None,
    nonce: str | None = None,
) -> Iterator[tuple[dict[str, str], Path]]:
    """Yield a child environment with a disposable external pycache prefix."""

    resolved_temp_root = (temp_root or Path(tempfile.gettempdir())).resolve(strict=True)
    if not resolved_temp_root.is_dir():
        raise NotADirectoryError(resolved_temp_root)
    if _is_within(resolved_temp_root, ROOT.resolve(strict=True)):
        raise ValueError("protected-source pycache prefix must be outside the repository")

    claim = _create_cache_claim(resolved_temp_root, _validated_nonce(nonce))
    env = dict(base_env)
    for name in tuple(env):
        if name.upper().startswith("PYTHON"):
            del env[name]
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPYCACHEPREFIX"] = str(claim.prefix)
    try:
        yield env, claim.prefix
    finally:
        _cleanup_cache_claim(claim)


def _validated_program(path: Path) -> Path:
    if not os.path.lexists(path) or _is_indirect(path) or not path.is_file():
        raise ValueError(f"protected healthcheck program must be a direct regular file: {path}")
    resolved = path.resolve(strict=True)
    if not _is_within(resolved, ROOT.resolve(strict=True)):
        raise ValueError(f"protected healthcheck program escapes repository root: {path}")
    return resolved


Runner = Callable[..., subprocess.CompletedProcess[object]]


def _run_program(
    program: Path,
    args: Sequence[str],
    *,
    base_env: Mapping[str, str] | None = None,
    temp_root: Path | None = None,
    nonce: str | None = None,
    runner: Runner = subprocess.run,
) -> int:
    with protected_source_env(
        os.environ if base_env is None else base_env,
        temp_root=temp_root,
        nonce=nonce,
    ) as (env, _prefix):
        _validated_program(CANONICAL_HEALTHCHECK)
        target = _validated_program(program)
        # This child executes only repository-owned Python.  Ignore inherited
        # PYTHON* startup settings and make UTF-8/no-bytecode behavior explicit
        # in argv so a caller environment cannot change import or I/O semantics.
        command = [sys.executable, "-E", "-X", "utf8", "-B", str(target), *args]
        completed = runner(command, cwd=ROOT, env=env, shell=False, check=False)
    return int(completed.returncode)


def run(
    args: Sequence[str],
    *,
    base_env: Mapping[str, str] | None = None,
    temp_root: Path | None = None,
    nonce: str | None = None,
    runner: Runner = subprocess.run,
) -> int:
    """Delegate to the unextended protected mirror (legacy low-level API)."""

    return _run_program(
        CANONICAL_HEALTHCHECK,
        args,
        base_env=base_env,
        temp_root=temp_root,
        nonce=nonce,
        runner=runner,
    )


def run_effective(
    args: Sequence[str],
    *,
    base_env: Mapping[str, str] | None = None,
    temp_root: Path | None = None,
    nonce: str | None = None,
    runner: Runner = subprocess.run,
) -> int:
    """Run the parity-checked effective protected plan used by the CLI."""

    runtime_sync = load_runtime_sync()
    with runtime_sync.protected_healthcheck_runtime_lock(ROOT, exclusive=False):
        runtime_sync.assert_runtime_ready(ROOT)
        return _run_program(
            EFFECTIVE_PROTECTED_HEALTHCHECK,
            args,
            base_env=base_env,
            temp_root=temp_root,
            nonce=nonce,
            runner=runner,
        )


def main(argv: Sequence[str] | None = None) -> int:
    try:
        return run_effective(list(sys.argv[1:] if argv is None else argv))
    except (FileExistsError, NotADirectoryError, OSError, RuntimeError, ValueError) as exc:
        print(f"protected-source healthcheck blocked: {exc}", file=sys.stderr)
        return INFRASTRUCTURE_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
