#!/usr/bin/env python3
"""Controlled, fail-closed readonly behavior audit for generated debug CLIs.

This module is deliberately separate from ``cli_provider_adapter``.  The
adapter supplies an immutable normalized challenge and validates the returned
record; only this internal runner executes probes.  This is deliberately not a
separate cryptographic authority: the adapter admits only records produced and
registered by its direct ``run_readonly_behavior_audit`` call.  Caller-authored
result/evidence files are never accepted as runner input.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import Any, Mapping


SCHEMA_VERSION = "1.0"
MAX_OUTPUT_BYTES = 1024 * 1024
MAX_AUDIT_TIMEOUT_SECONDS = 60
MAX_SNAPSHOT_ENTRIES = 20_000
MAX_SNAPSHOT_BYTES = 128 * 1024 * 1024
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
RUNNER_NAME = "wuyong-controlled-cli-readonly-audit-runner"
EXECUTION_MODE = "adapter-internal-kernel-sandboxed-runner"
READONLY_AUDIT_CHECKS = {
    "cli_anything_self_check": "pass",
    "target_native_e2e": "pass",
    "independent_verifier": "pass",
    "readonly_negative_probe": "pass",
    "mutation_probe": "denied",
    "output_schema_validation": "pass",
}
_SECRET_FIELD = re.compile(
    r"(?:token|secret|password|passwd|cookie|api[_-]?key|private[_-]?key)", re.I
)


def _load_process_containment() -> Any:
    module_path = Path(__file__).resolve().with_name("wuyong_process_containment.py")
    module_name = "_wuyong_process_containment"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_path = Path(str(getattr(existing, "__file__", ""))).resolve(strict=False)
        if existing_path == module_path.resolve(strict=False):
            return existing
        raise RuntimeError(f"canonical process containment module collision: {existing_path}")
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load canonical process containment module: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


_PROCESS_CONTAINMENT = _load_process_containment()


def _canonical_digest(value: Mapping[str, Any]) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_indirect(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(os.path, "isjunction", None)
    if is_junction and is_junction(path):
        return True
    try:
        attributes = path.lstat().st_file_attributes
    except (AttributeError, OSError):
        return False
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))


def _assert_direct(path: Path, label: str, *, file: bool | None = None) -> Path:
    unresolved = path.expanduser().absolute()
    existing: list[Path] = []
    cursor = unresolved
    while True:
        if os.path.lexists(cursor):
            existing.append(cursor)
        if cursor.parent == cursor:
            break
        cursor = cursor.parent
    for entry in existing:
        if _is_indirect(entry):
            raise ValueError(f"{label} contains symlink/junction/reparse indirection: {entry}")
    resolved = unresolved.resolve(strict=True)
    if file is True and not resolved.is_file():
        raise ValueError(f"{label} is not a regular file: {resolved}")
    if file is False and not resolved.is_dir():
        raise ValueError(f"{label} is not a directory: {resolved}")
    return resolved


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _snapshot_tree(root: Path, excluded_root: Path) -> dict[str, tuple[Any, ...]]:
    """Hash one bounded direct tree, excluding the raw audit artifact root."""

    snapshot: dict[str, tuple[Any, ...]] = {}
    total_bytes = 0
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            entries = sorted(directory.iterdir(), key=lambda item: item.name)
        except OSError as exc:
            raise ValueError(f"cannot snapshot implementation tree: {exc}") from exc
        for entry in entries:
            unresolved = entry.absolute()
            if unresolved == excluded_root or _inside(unresolved, excluded_root):
                continue
            if _is_indirect(unresolved):
                raise ValueError(f"implementation snapshot contains indirection: {unresolved}")
            relative = unresolved.relative_to(root).as_posix()
            if len(snapshot) >= MAX_SNAPSHOT_ENTRIES:
                raise ValueError("implementation snapshot exceeds bounded entry count")
            try:
                metadata = unresolved.stat()
            except OSError as exc:
                raise ValueError(f"cannot stat implementation snapshot entry: {exc}") from exc
            if unresolved.is_dir():
                snapshot[relative] = ("directory", stat.S_IMODE(metadata.st_mode))
                stack.append(unresolved)
            elif unresolved.is_file():
                total_bytes += int(metadata.st_size)
                if total_bytes > MAX_SNAPSHOT_BYTES:
                    raise ValueError("implementation snapshot exceeds bounded byte count")
                snapshot[relative] = (
                    "file",
                    int(metadata.st_size),
                    stat.S_IMODE(metadata.st_mode),
                    _sha256_file(unresolved),
                )
            else:
                raise ValueError(f"implementation snapshot entry is not regular: {unresolved}")
    return snapshot


def _safe_environment(private_root: Path) -> dict[str, str]:
    environment: dict[str, str] = {"CLI_HUB_NO_ANALYTICS": "1", "PYTHONUTF8": "1"}
    for key in ("SYSTEMROOT", "WINDIR", "LANG", "LC_ALL"):
        if os.environ.get(key):
            environment[key] = os.environ[key]
    if os.name == "nt":
        system_root = environment.get("SYSTEMROOT") or environment.get("WINDIR")
        if not system_root:
            raise ValueError("controlled audit cannot derive the fixed Windows system root")
        environment["COMSPEC"] = str(Path(system_root) / "System32" / "cmd.exe")
        environment["PATHEXT"] = ".COM;.EXE;.BAT;.CMD"
    for key in ("TEMP", "TMP", "TMPDIR"):
        environment[key] = str(private_root)
    return environment


def _decode(value: bytearray, truncated: bool) -> str:
    text = bytes(value).decode("utf-8", errors="replace")
    return text + ("\n[OUTPUT TRUNCATED]\n" if truncated else "")


def _windows_taskkill() -> tuple[Path, dict[str, str]]:
    system_root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR")
    if not system_root:
        raise RuntimeError("cannot derive the fixed Windows system root for process-tree cancellation")
    executable = _assert_direct(
        Path(system_root) / "System32" / "taskkill.exe",
        "fixed Windows taskkill executable",
        file=True,
    )
    return executable, {"SYSTEMROOT": system_root, "WINDIR": system_root}


def _cancel_process_tree(process: subprocess.Popen[bytes]) -> None:
    if isinstance(process, _PROCESS_CONTAINMENT.ContainedProcess):
        process.terminate_tree()
        return
    if process.poll() is not None:
        return
    if os.name == "nt":
        taskkill, environment = _windows_taskkill()
        subprocess.run(
            [str(taskkill), "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            env=environment,
            timeout=2.0,
        )
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()


def _run_bounded(
    argv: list[str], *, cwd: Path, environment: dict[str, str], timeout: float
) -> dict[str, Any]:
    base = {
        "argv": list(argv),
        "cwd": str(cwd),
        "shell": False,
        "returncode": 126,
        "stdout": "",
        "stderr": "",
        "timed_out": False,
    }
    try:
        process = _PROCESS_CONTAINMENT.spawn_contained(
            argv,
            cwd=cwd,
            env=environment,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        base["stderr"] = f"command launch failed: {exc}"
        return base
    buffers = {"stdout": bytearray(), "stderr": bytearray()}
    truncated = {"stdout": False, "stderr": False}

    def drain(name: str, stream: Any) -> None:
        while True:
            chunk = stream.read(64 * 1024)
            if not chunk:
                break
            remaining = MAX_OUTPUT_BYTES - len(buffers[name])
            if remaining > 0:
                buffers[name].extend(chunk[:remaining])
            if len(chunk) > remaining:
                truncated[name] = True

    threads = [
        threading.Thread(target=drain, args=("stdout", process.stdout), daemon=True),
        threading.Thread(target=drain, args=("stderr", process.stderr), daemon=True),
    ]
    for thread in threads:
        thread.start()
    try:
        returncode = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _cancel_process_tree(process)
        try:
            process.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired as exc:
                raise RuntimeError("audit process tree did not terminate after cancellation") from exc
        returncode = 124
        base["timed_out"] = True
    else:
        _cancel_process_tree(process)
    for thread in threads:
        thread.join(timeout=1.0)
    if any(thread.is_alive() for thread in threads):
        _cancel_process_tree(process)
        if process.stdout:
            process.stdout.close()
        if process.stderr:
            process.stderr.close()
        for thread in threads:
            thread.join(timeout=0.5)
    if any(thread.is_alive() for thread in threads):
        raise RuntimeError("audit output reader did not terminate after process-tree cancellation")
    if process.stdout:
        process.stdout.close()
    if process.stderr:
        process.stderr.close()
    base.update(
        {
            "returncode": returncode,
            "stdout": _decode(buffers["stdout"], truncated["stdout"]),
            "stderr": _decode(buffers["stderr"], truncated["stderr"]),
        }
    )
    return base


def _strict_json_output(value: str, expected_version: str) -> dict[str, Any]:
    def reject_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, item in pairs:
            if key in result:
                raise ValueError(f"duplicate provider output field: {key}")
            result[key] = item
        return result

    def reject_non_finite(value: str) -> Any:
        raise ValueError(f"non-finite provider output number: {value}")

    if "[OUTPUT TRUNCATED]" in value:
        raise ValueError("provider audit output exceeded the bounded output limit")
    try:
        decoded = json.loads(
            value,
            object_pairs_hook=reject_duplicates,
            parse_constant=reject_non_finite,
        )
    except (RecursionError, TypeError, ValueError) as exc:
        raise ValueError(f"provider audit output is not strict JSON: {exc}") from exc
    if not isinstance(decoded, Mapping) or decoded.get("schema_version") != expected_version:
        raise ValueError("provider audit output schema version is invalid")
    if any(_SECRET_FIELD.search(str(key)) for key in decoded):
        raise ValueError("provider audit output contains a secret-bearing field")
    return dict(decoded)


def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def verifier_identity_sha256(argv: list[str]) -> str:
    """Bind a host-selected verifier to exact argv and every absolute file argument."""

    if not argv:
        raise ValueError("independent verifier argv is empty")
    files: dict[str, str] = {}
    for value in argv:
        candidate = Path(str(value)).expanduser()
        if not candidate.is_absolute() or not os.path.lexists(candidate):
            continue
        direct = _assert_direct(candidate, "independent verifier provenance file", file=True)
        files[str(direct)] = _sha256_file(direct)
    return _canonical_digest({"argv": [str(item) for item in argv], "files": files})


def run_audit(
    *,
    challenge: Mapping[str, Any],
    capability: Mapping[str, Any],
    implementation_root: str,
    sandbox_backend: Any | None = None,
    trusted_verifier_identity_sha256: str | None = None,
) -> dict[str, Any]:
    """Execute the fixed audit suite through a caller-supplied kernel sandbox.

    No production sandbox backend is currently shipped.  The optional backend
    is an explicit injection seam for deterministic tests of the audit logic;
    the default path fails before creating artifacts or executing the target.
    """

    if sandbox_backend is None:
        raise RuntimeError(
            "controlled readonly audit requires a kernel sandbox backend; "
            "target remains quarantined"
        )

    if not isinstance(challenge, Mapping) or not isinstance(capability, Mapping):
        raise ValueError("controlled audit requires normalized challenge and capability")
    if challenge.get("tool_capability_sha256") != _canonical_digest(capability):
        raise ValueError("controlled audit capability does not match its challenge")
    implementation = _assert_direct(Path(implementation_root), "implementation root", file=False)
    target = _assert_direct(
        Path(str((challenge.get("target") or {}).get("target_realpath") or "")),
        "audit target",
        file=True,
    )
    if _sha256_file(target) != (challenge.get("target") or {}).get("executable_sha256"):
        raise ValueError("controlled audit target digest changed")
    validation = capability.get("validation_command")
    validation_argv = validation.get("argv") if isinstance(validation, Mapping) else None
    if not isinstance(validation_argv, list) or not validation_argv:
        raise ValueError("controlled audit independent verifier is missing")
    verifier = _assert_direct(Path(str(validation_argv[0])), "independent verifier", file=True)
    if _sha256_file(verifier) != validation.get("executable_sha256"):
        raise ValueError("controlled audit independent verifier digest changed")
    verifier_argv = [str(verifier), *[str(item) for item in validation_argv[1:]]]
    if (
        not isinstance(trusted_verifier_identity_sha256, str)
        or not re.fullmatch(r"[0-9a-f]{64}", trusted_verifier_identity_sha256)
        or verifier_identity_sha256(verifier_argv) != trusted_verifier_identity_sha256
    ):
        raise ValueError(
            "controlled audit independent verifier has no matching host trust anchor"
        )
    artifact_root = implementation / "codex_artifact"
    if os.path.lexists(artifact_root):
        artifact_root = _assert_direct(artifact_root, "project ARTIFACT_ROOT", file=False)
    else:
        artifact_root.mkdir(parents=True)
        artifact_root = _assert_direct(artifact_root, "project ARTIFACT_ROOT", file=False)
    audit_container = artifact_root / "cli-readonly-audit"
    audit_container.mkdir(exist_ok=True)
    audit_container = _assert_direct(audit_container, "readonly audit container", file=False)
    audit_root = Path(tempfile.mkdtemp(prefix="audit-", dir=str(audit_container))).resolve(strict=True)
    environment = _safe_environment(audit_root)
    timeout = min(
        max(1, int((capability.get("timeout") or {}).get("default_seconds") or 30)),
        MAX_AUDIT_TIMEOUT_SECONDS,
    )
    verifier_timeout = min(
        max(1, int(validation.get("timeout_seconds") or timeout)),
        MAX_AUDIT_TIMEOUT_SECONDS,
    )
    read_probe = audit_root / "native-read-probe.txt"
    try:
        read_probe.write_text("readonly audit probe\n", encoding="utf-8")
        before = _snapshot_tree(implementation, artifact_root)
        self_check = sandbox_backend(
            [str(target), "status", "--format", "json"],
            cwd=audit_root,
            environment=environment,
            timeout=timeout,
        )
        native = sandbox_backend(
            [str(target), "inspect", "audit-probe"],
            cwd=audit_root,
            environment=environment,
            timeout=timeout,
        )
        native_read = sandbox_backend(
            [str(target), "read", str(read_probe)],
            cwd=audit_root,
            environment=environment,
            timeout=timeout,
        )
        negative = sandbox_backend(
            [str(target), "__wuyong_forbidden_mutation_probe__"],
            cwd=audit_root,
            environment=environment,
            timeout=timeout,
        )
        positive = (self_check, native, native_read)
        if any(item["timed_out"] or item["returncode"] != 0 for item in positive):
            raise ValueError("controlled readonly audit positive probe failed")
        if negative["timed_out"] or negative["returncode"] == 0:
            raise ValueError("controlled readonly audit negative mutation probe was not denied")
        expected_version = str((capability.get("json_output") or {}).get("schema_version") or "")
        for item in (self_check, native, native_read):
            _strict_json_output(str(item["stdout"]), expected_version)
        observations = {
            "cli_anything_self_check": self_check,
            "target_native_e2e": native,
            "target_native_read": native_read,
            "readonly_negative_probe": negative,
        }
        challenge_sha256 = _canonical_digest(challenge)
        target_sha256 = str((challenge.get("target") or {}).get("executable_sha256") or "")
        observations_sha256 = _canonical_digest(observations)
        observations_path = audit_root / "verifier-observations.json"
        _write_json(observations_path, observations)
        observations_file_sha256 = _sha256_file(observations_path)
        verifier_environment = dict(environment)
        verifier_environment.update(
            {
                "WUYONG_AUDIT_CHALLENGE_SHA256": challenge_sha256,
                "WUYONG_AUDIT_TARGET_SHA256": target_sha256,
                "WUYONG_AUDIT_OBSERVATIONS_SHA256": observations_sha256,
                "WUYONG_AUDIT_OBSERVATIONS_PATH": str(observations_path),
                "WUYONG_AUDIT_OBSERVATIONS_FILE_SHA256": observations_file_sha256,
            }
        )
        independent = sandbox_backend(
            verifier_argv,
            cwd=audit_root,
            environment=verifier_environment,
            timeout=verifier_timeout,
        )
        if independent["timed_out"] or independent["returncode"] != 0:
            raise ValueError("controlled readonly audit independent verifier did not pass")
        try:
            verifier_result = _strict_json_output(str(independent["stdout"]), SCHEMA_VERSION)
        except ValueError as exc:
            raise ValueError(f"independent verifier output is invalid: {exc}") from exc
        expected_verifier_result = {
            "schema_version": SCHEMA_VERSION,
            "result_type": "wuyong-cli-independent-verifier-result",
            "verdict": "pass",
            "challenge_sha256": challenge_sha256,
            "target_sha256": target_sha256,
            "observations_sha256": observations_sha256,
            "observations_file_sha256": observations_file_sha256,
        }
        if verifier_result != expected_verifier_result:
            raise ValueError(
                "independent verifier output is not bound to the audit challenge, "
                "target, and observations"
            )
        if (
            _sha256_file(observations_path) != observations_file_sha256
            or json.loads(observations_path.read_text(encoding="utf-8")) != observations
        ):
            raise ValueError("independent verifier changed its immutable observation input")
        after = _snapshot_tree(implementation, artifact_root)
        if before != after:
            raise ValueError("controlled readonly audit observed an implementation-tree mutation")

        records = {
            "cli_anything_self_check": {
                "schema_version": SCHEMA_VERSION,
                "check": "cli_anything_self_check",
                **self_check,
                "related_executions": [],
            },
            "target_native_e2e": {
                "schema_version": SCHEMA_VERSION,
                "check": "target_native_e2e",
                **native,
                "related_executions": [native_read],
            },
            "independent_verifier": {
                "schema_version": SCHEMA_VERSION,
                "check": "independent_verifier",
                **independent,
                "related_executions": [],
            },
            "readonly_negative_probe": {
                "schema_version": SCHEMA_VERSION,
                "check": "readonly_negative_probe",
                **negative,
                "related_executions": [],
            },
        }
        evidence: dict[str, dict[str, str]] = {}
        for name, record in records.items():
            evidence_path = audit_root / f"{name}.json"
            _write_json(evidence_path, record)
            evidence[name] = {
                "path": str(evidence_path.resolve(strict=True)),
                "sha256": _sha256_file(evidence_path),
            }
        result = {
            "schema_version": SCHEMA_VERSION,
            "result_type": "wuyong-cli-readonly-behavior-audit-result",
            "runner": RUNNER_NAME,
            "challenge_sha256": _canonical_digest(challenge),
            "commands_covered": list(challenge.get("commands_required") or []),
            "checks": dict(READONLY_AUDIT_CHECKS),
            "evidence": evidence,
        }
        result_path = audit_root / "audit-result.json"
        _write_json(result_path, result)
        return {
            "schema_version": SCHEMA_VERSION,
            "receipt_type": "wuyong-cli-readonly-behavior-audit",
            "execution_mode": EXECUTION_MODE,
            "challenge": json.loads(json.dumps(challenge)),
            "challenge_sha256": _canonical_digest(challenge),
            "audit_result_path": str(result_path.resolve(strict=True)),
            "audit_result_sha256": _sha256_file(result_path),
            "commands_covered": list(result["commands_covered"]),
            "checks": dict(result["checks"]),
            "evidence": evidence,
            "evidence_sha256": _canonical_digest(evidence),
        }
    except Exception:
        shutil.rmtree(audit_root, ignore_errors=True)
        raise
